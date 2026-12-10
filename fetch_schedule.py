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
    table_data = None

    for frame in frames:
        try:
            res = frame.evaluate("""() => {
                const tables = Array.from(document.querySelectorAll('table'));
                const tkb = tables.find(t => t.innerText.includes('Mã lớp') && t.innerText.includes('Thứ 2'));
                if (!tkb) return null;

                const trs = Array.from(tkb.querySelectorAll('tr'));
                const grid = [];
                for (let r = 0; r < trs.length; r++) {
                    if (!grid[r]) grid[r] = [];
                    let c = 0;
                    const cells = Array.from(trs[r].querySelectorAll('td, th'));
                    for (const cell of cells) {
                        while (grid[r][c]) c++;
                        const rs = parseInt(cell.getAttribute('rowspan') || '1', 10);
                        const cs = parseInt(cell.getAttribute('colspan') || '1', 10);
                        const text = cell.innerText.trim();
                        for (let dr = 0; dr < rs; dr++) {
                            if (!grid[r + dr]) grid[r + dr] = [];
                            for (let dc = 0; dc < cs; dc++) {
                                grid[r + dr][c + dc] = {
                                    text: text,
                                    rowspan: rs,
                                    colspan: cs,
                                    isOrigin: (dr === 0 && dc === 0)
                                };
                            }
                        }
                        c += cs;
                    }
                }
                return grid;
            }""")
            if res:
                table_data = res
                target_frame = frame
                break
        except Exception:
            continue

    page_text = target_frame.inner_text("body")
    
    # Lấy đúng số tuần từ chuỗi "TUẦN 19" hoặc dùng số tuần đang chọn (current_w)
    week_match = re.search(r"TUẦN\s*(\d+)", page_text, re.I)
    week_num = int(week_match.group(1)) if week_match else current_w
    
    date_matches = re.findall(r"(\d{2}/\d{2}/\d{4})", page_text)
    if len(date_matches) < 2:
        return None
        
    d1 = datetime.strptime(date_matches[0], "%d/%m/%Y")
    d2 = datetime.strptime(date_matches[1], "%d/%m/%Y")
    from_date = d1.strftime("%Y-%m-%d")
    to_date = d2.strftime("%Y-%m-%d")

    items = []
    if not table_data:
        return None

    # Tìm đúng vị trí cột của từng ngày từ Thứ 2 -> Chủ nhật trên hàng tiêu đề
    day_cols = {} # {2: col_index, 3: col_index, ..., 8: col_index}
    header_row_idx = -1
    col_buoi = -1
    col_tiet = -1

    day_names = {
        "thứ 2": 2, "thứ 3": 3, "thứ 4": 4,
        "thứ 5": 5, "thứ 6": 6, "thứ 7": 7, "chủ nhật": 8
    }

    for r_idx, row in enumerate(table_data):
        texts = [c["text"].strip().lower() if c else "" for c in row]
        if "thứ 2" in texts and "thứ 3" in texts:
            header_row_idx = r_idx
            for c_idx, txt in enumerate(texts):
                if txt in day_names:
                    day_cols[day_names[txt]] = c_idx
                elif txt == "buổi":
                    col_buoi = c_idx
                elif txt == "tiết":
                    col_tiet = c_idx
            break

    if header_row_idx == -1 or len(day_cols) < 7:
        return None

    for r_idx in range(header_row_idx + 1, len(table_data)):
        row = table_data[r_idx]
        if not row:
            continue

        buoi = row[col_buoi]["text"].strip() if (col_buoi != -1 and col_buoi < len(row) and row[col_buoi]) else "Sáng"
        tiet_bat_dau_str = row[col_tiet]["text"].strip() if (col_tiet != -1 and col_tiet < len(row) and row[col_tiet]) else ""
        tiet_bd = int(tiet_bat_dau_str) if tiet_bat_dau_str.isdigit() else 1

        # Quét chính xác theo từng cột ngày đã ánh xạ (2 = Thứ 2 ... 8 = Chủ nhật)
        for day_num, c_idx in day_cols.items():
            if c_idx >= len(row) or not row[c_idx]:
                continue
            cell_info = row[c_idx]
            if not cell_info["isOrigin"]:
                continue

            raw_text = cell_info["text"].strip()
            if not raw_text or len(raw_text) < 2 or raw_text.lower() in day_names:
                continue

            rs = cell_info["rowspan"]
            tiet_kt = tiet_bd + rs - 1
            tiet_label = f"Tiết {tiet_bd}-{tiet_kt}" if rs > 1 else f"Tiết {tiet_bd}"

            lines = [l.strip() for l in raw_text.split("\n") if l.strip()]
            ten_mon = lines[0].lstrip("* ").strip()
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
                "d": day_num,
                "b": buoi,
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

    # Sắp xếp các môn trong tuần theo đúng thứ tự từ Thứ 2 -> Chủ nhật, sau đó theo Buổi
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
        page = browser.new_page()
        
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
