import os
import json
import re
from datetime import datetime
from playwright.sync_api import sync_playwright
import firebase_admin
from firebase_admin import credentials, firestore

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
    rows_data = None

    for frame in frames:
        try:
            res = frame.evaluate("""() => {
                const tables = Array.from(document.querySelectorAll('table'));
                const tkb = tables.find(t => t.innerText.includes('Mã lớp') && t.innerText.includes('Thứ 2'));
                if (!tkb) return null;

                return Array.from(tkb.querySelectorAll('tr')).map(tr => {
                    return Array.from(tr.querySelectorAll('td, th')).map(cell => ({
                        text: cell.innerText.trim(),
                        rowspan: parseInt(cell.getAttribute('rowspan') || '1', 10),
                        colspan: parseInt(cell.getAttribute('colspan') || '1', 10)
                    }));
                });
            }""")
            if res:
                rows_data = res
                target_frame = frame
                break
        except Exception:
            continue

    page_text = target_frame.inner_text("body")
    date_matches = re.findall(r"(\d{2}/\d{2}/\d{4})", page_text)
    if len(date_matches) < 2:
        return None
        
    d1 = datetime.strptime(date_matches[0], "%d/%m/%Y")
    d2 = datetime.strptime(date_matches[1], "%d/%m/%Y")
    from_date = d1.strftime("%Y-%m-%d")
    to_date = d2.strftime("%Y-%m-%d")

    if not rows_data:
        return None

    items = []
    current_buoi = "Sáng"
    tiet_counter = 0

    for row in rows_data:
        texts = [c["text"] for c in row]
        full_row_str = " ".join(texts)

        if any(k in full_row_str for k in ["Thứ 2", "THỜI KHOÁ BIỂU", "THỜI KHÓA BIỂU", "Lưu ý:", "Bình Dương", "NGƯỜI LẬP BIỂU"]):
            continue
        if len(row) < 7:
            continue

        prefix_cells = row[:-7]
        for c in prefix_cells:
            if c["text"] in ["Sáng", "Chiều", "Tối"]:
                current_buoi = c["text"]

        tiet_bd = 0
        for c in prefix_cells:
            if c["text"].isdigit():
                tiet_bd = int(c["text"])
                break
        if tiet_bd == 0:
            tiet_counter += 1
            tiet_bd = tiet_counter
        else:
            tiet_counter = tiet_bd

        week_cells = row[-7:]
        for idx, cell in enumerate(week_cells):
            raw_text = cell["text"]
            if not raw_text or len(raw_text) < 2:
                continue
            if any(k in raw_text for k in ["Lưu ý:", "Bình Dương", "NGƯỜI LẬP BIỂU"]):
                continue

            lines = [l.strip() for l in raw_text.split("\n") if l.strip()]
            ten_mon = lines[0].lstrip("* ").strip()
            if ten_mon.lower() == "chào cờ":
                continue

            rs = cell["rowspan"]
            tiet_kt = tiet_bd + rs - 1
            tiet_label = f"Tiết {tiet_bd}-{tiet_kt}" if rs > 1 else f"Tiết {tiet_bd}"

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
                "d": idx + 2,
                "b": current_buoi,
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
        "w": current_w,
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
                print(f"Da lay xong Tuan {w}")
                all_weeks.append(w_data)
        
        if all_weeks:
            cred_dict = json.loads(os.environ["FIREBASE_KEY"])
            cred = credentials.Certificate(cred_dict)
            firebase_admin.initialize_app(cred)
            db = firestore.client()
            
            db.collection("lich_hoc").document("lop_43E").set({
                "weeks": all_weeks,
                "updated_at": datetime.now().isoformat()
            })
            print(f"Da day thanh cong {len(all_weeks)} tuan len Firebase!")
            
        browser.close()

if __name__ == "__main__":
    main()
