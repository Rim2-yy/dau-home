import json
import re
from datetime import datetime
from playwright.sync_api import sync_playwright

def map_subject(name):
    low = name.lower()
    if "ipa" in low or "phát âm" in low:
        return "Phát âm IPA"
    if "ngữ pháp" in low:
        return "Ngữ pháp tiếng Anh"
    if "tiếng anh" in low:
        return "Tiếng Anh cơ bản"
    if "pháp luật" in low:
        return "Pháp luật"
    if "chính trị" in low:
        return "Chính trị"
    return ""

def native_select(page, keyword, exact=False):
    frames = [page.main_frame] + page.frames
    for frame in frames:
        selects = frame.locator("select")
        count = selects.count()
        for i in range(count):
            sel = selects.nth(i)
            options = sel.locator("option").all_inner_texts()
            for opt_text in options:
                clean_opt = re.sub(r"\s+", "", opt_text)
                clean_kw = re.sub(r"\s+", "", keyword)
                matched = (clean_opt == clean_kw) if exact else (clean_kw in clean_opt)
                if matched:
                    print(f"Da chon '{opt_text.strip()}'...")
                    sel.select_option(label=opt_text)
                    page.wait_for_timeout(2000)
                    return True
    return False

def parse_sims_table(page, current_w):
    frames = [page.main_frame] + page.frames
    target_frame = page.main_frame
    extracted = None

    for frame in frames:
        try:
            # Dùng tọa độ hiển thị thực tế (BoundingBox) để khớp 100% cột Thứ 2 -> Chủ nhật và hàng Tiết 1 -> 10
            res = frame.evaluate("""() => {
                const tables = Array.from(document.querySelectorAll('table'));
                const tkb = tables.find(t => t.innerText.includes('Mã lớp') && t.innerText.includes('Thứ 2'));
                if (!tkb) return null;

                const dayHeaders = [];
                const tietRows = [];
                const buoiRows = [];
                const allCells = Array.from(tkb.querySelectorAll('td, th'));

                const dayMap = {
                    'thứ 2': 2, 'thứ 3': 3, 'thứ 4': 4,
                    'thứ 5': 5, 'thứ 6': 6, 'thứ 7': 7, 'chủ nhật': 8
                };

                // 1. Lấy tọa độ X của 7 cột Thứ 2 -> Chủ nhật
                for (const cell of allCells) {
                    const txt = cell.innerText.trim().toLowerCase();
                    if (dayMap[txt]) {
                        const rect = cell.getBoundingClientRect();
                        dayHeaders.push({ d: dayMap[txt], left: rect.left, right: rect.right, centerX: (rect.left + rect.right) / 2 });
                    }
                }
                if (dayHeaders.length < 7) return null;

                // 2. Lấy tọa độ Y của các hàng Tiết (1..12) và Buổi (Sáng/Chiều/Tối)
                for (const cell of allCells) {
                    const txt = cell.innerText.trim();
                    const rect = cell.getBoundingClientRect();
                    if (/^(1|2|3|4|5|6|7|8|9|10|11|12)$/.test(txt) && rect.left < dayHeaders[0].left) {
                        tietRows.push({ tiet: parseInt(txt, 10), top: rect.top, bottom: rect.bottom, centerY: (rect.top + rect.bottom) / 2 });
                    }
                    if (['Sáng', 'Chiều', 'Tối'].includes(txt) && rect.left < dayHeaders[0].left) {
                        buoiRows.push({ buoi: txt, top: rect.top, bottom: rect.bottom });
                    }
                }

                // 3. Quét tất cả các ô nằm bên dưới hàng tiêu đề và nằm trong vùng cột Thứ 2 -> Chủ nhật
                const headerBottom = Math.max(...dayHeaders.map(h => h.left ? cellBottom(tkb) : 0));
                function cellBottom(table) {
                    const th = Array.from(table.querySelectorAll('td, th')).find(c => c.innerText.trim().toLowerCase() === 'thứ 2');
                    return th ? th.getBoundingClientRect().bottom : 0;
                }
                const minTop = cellBottom(tkb) - 2;

                const results = [];
                for (const cell of allCells) {
                    const txt = cell.innerText.trim();
                    if (!txt || txt.length < 2) continue;
                    const rect = cell.getBoundingClientRect();
                    if (rect.top < minTop) continue;

                    const centerX = (rect.left + rect.right) / 2;
                    const matchedDay = dayHeaders.find(h => centerX >= h.left - 5 && centerX <= h.right + 5);
                    if (!matchedDay) continue;

                    // Tìm các tiết nằm trong chiều cao của ô môn học này
                    const matchedTiets = tietRows
                        .filter(t => t.centerY >= rect.top - 3 && t.centerY <= rect.bottom + 3)
                        .map(t => t.tiet)
                        .sort((a, b) => a - b);

                    const centerY = (rect.top + rect.bottom) / 2;
                    const matchedBuoi = buoiRows.find(b => centerY >= b.top - 5 && centerY <= b.bottom + 5);

                    results.push({
                        d: matchedDay.d,
                        b: matchedBuoi ? matchedBuoi.buoi : (matchedTiets[0] >= 6 ? 'Chiều' : 'Sáng'),
                        tiets: matchedTiets,
                        text: txt
                    });
                }
                return results;
            }""")
            if res is not None:
                extracted = res
                target_frame = frame
                break
        except Exception:
            continue

    page_text = target_frame.inner_text("body")
    week_match = re.search(r"TUẦN\s*(\d+)", page_text, re.I)
    week_num = int(week_match.group(1)) if week_match else current_w
    
    date_matches = re.findall(r"(\d{2}/\d{2}/\d{4})", page_text)
    if len(date_matches) < 2:
        return None
        
    d1 = datetime.strptime(date_matches[0], "%d/%m/%Y")
    d2 = datetime.strptime(date_matches[1], "%d/%m/%Y")
    from_date = d1.strftime("%Y-%m-%d")
    to_date = d2.strftime("%Y-%m-%d")

    if not extracted:
        return None

    items = []
    for cell in extracted:
        raw_text = cell["text"]
        lines = [l.strip() for l in raw_text.split("\n") if l.strip()]
        if not lines:
            continue

        ten_mon = lines[0].lstrip("* ").strip()
        # Bỏ qua ô Chào cờ nếu bạn không muốn hiện thành 1 môn học riêng, hoặc giữ lại tùy ý
        if ten_mon.lower() == "chào cờ":
            continue

        tiets = cell.get("tiets", [])
        if len(tiets) > 1:
            tiet_label = f"Tiết {tiets[0]}-{tiets[-1]}"
        elif len(tiets) == 1:
            tiet_label = f"Tiết {tiets[0]}"
        else:
            tiet_label = ""

        phong = ""
        gvs = []
        ghi_chu = ""

        for line in lines[1:]:
            low = line.lower()
            if "phòng" in low or "sân" in low or line.startswith("P.") or line.startswith("P "):
                phong = line
            elif "thi" in low or re.match(r"^\d+/\d+$", line):
                ghi_chu = line.replace("Ca - ", "Thi ").replace("(Thi)", "")
            elif "chào cờ" in low:
                continue
            else:
                gvs.append(line)

        item = {
            "d": cell["d"],
            "b": cell["b"],
            "t": tiet_label,
            "n": ten_mon,
            "r": phong,
            "g": ", ".join(gvs)
        }
        if ghi_chu:
            item["x"] = ghi_chu
        go_target = map_subject(ten_mon)
        if go_target:
            item["go"] = go_target
        items.append(item)

    if not items:
        return None

    buoi_order = {"Sáng": 1, "Chiều": 2, "Tối": 3}
    items.sort(key=lambda x: (x["d"], buoi_order.get(x["b"], 4)))

    return {
        "w": week_num,
        "from": from_date,
        "to": to_date,
        "hk": "HK1 · 2026-2027",
        "cls": "Lớp 43E",
        "items": items
    }

def click_search(page):
    btn = page.locator("input[value*='Tìm kiếm'], button:has-text('Tìm kiếm')").first
    if btn.count() > 0:
        btn.click()
        page.wait_for_timeout(2500)

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        
        page.goto("https://nln.phanmemdaotao.edu.vn/", timeout=60000, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        
        tkb_link = page.locator("a:has-text('TKB Tuần của lớp')").first
        if tkb_link.count() > 0:
            tkb_link.click()
            page.wait_for_timeout(3000)
        else:
            page.goto("https://nln.phanmemdaotao.edu.vn/Pages/Sims/ScheduleOfClass.aspx?pt=4", timeout=60000)
            page.wait_for_timeout(3000)
        
        native_select(page, "2026-2027")
        native_select(page, "1", exact=True)
        native_select(page, "Ngoại ngữ")
        native_select(page, "K43")
        native_select(page, "43E")
        
        all_weeks = []
        for w in range(19, 30):
            if not native_select(page, f"Tuần {w}", exact=True):
                break
            click_search(page)
            w_data = parse_sims_table(page, w)
            if w_data:
                print(f"Da lay xong Tuan {w}:", json.dumps(w_data, ensure_ascii=False))
                all_weeks.append(w_data)
        
        if all_weeks:
            with open("lich_hoc.json", "w", encoding="utf-8") as f:
                json.dump(all_weeks, f, ensure_ascii=False, indent=2)
            print(f"Hoan tat! Da luu {len(all_weeks)} tuan.")
            
        browser.close()

if __name__ == "__main__":
    main()
