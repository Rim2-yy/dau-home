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

def select_by_option_text(page, target_text):
    # Tự tìm ô dropdown nào có chứa đúng dòng chữ cần chọn (bỏ qua tên ID)
    found = page.evaluate("""(target) => {
        const selects = Array.from(document.querySelectorAll('select'));
        for (const sel of selects) {
            const opt = Array.from(sel.options).find(o => o.text.trim() === target);
            if (opt) {
                sel.value = opt.value;
                sel.dispatchEvent(new Event('change', { bubbles: true }));
                return true;
            }
        }
        return false;
    }""", target_text)
    if not found:
        raise Exception(f"Khong tim thay lua chon: {target_text}")
    page.wait_for_timeout(2000) # Chờ ASP.NET postback load lại trang

def parse_table(page):
    rows = page.evaluate("""() => {
        const tables = Array.from(document.querySelectorAll('table'));
        const tkbTable = tables.sort((a, b) => b.innerText.length - a.innerText.length)[0];
        if (!tkbTable) return [];
        return Array.from(tkbTable.querySelectorAll('tr')).map(tr => 
            Array.from(tr.querySelectorAll('td, th')).map(td => td.innerText.trim())
        );
    }""")
    
    page_text = page.inner_text("body")
    week_match = re.search(r"Tuần\s*(\d+)", page_text)
    week_num = int(week_match.group(1)) if week_match else 19
    
    date_matches = re.findall(r"(\d{2}/\d{2}/\d{4})", page_text)
    from_date = "2026-12-07"
    to_date = "2026-12-13"
    if len(date_matches) >= 2:
        d1 = datetime.strptime(date_matches[0], "%d/%m/%Y")
        d2 = datetime.strptime(date_matches[1], "%d/%m/%Y")
        from_date = d1.strftime("%Y-%m-%d")
        to_date = d2.strftime("%Y-%m-%d")

    items = []
    for row in rows:
        if not row: continue
        buoi = ""
        if "sáng" in row[0].lower(): buoi = "Sáng"
        elif "chiều" in row[0].lower(): buoi = "Chiều"
        elif "tối" in row[0].lower(): buoi = "Tối"
        
        if buoi:
            for c_idx in range(1, min(len(row), 8)):
                cell = row[c_idx]
                if not cell or len(cell) < 3: continue
                
                lines = [l.strip() for l in cell.split('\n') if l.strip()]
                ten_mon = lines[0]
                tiet, phong, gv, ghi_chu = "", "", "", ""
                
                for line in lines[1:]:
                    if "tiết" in line.lower(): tiet = line
                    elif "phòng" in line.lower(): phong = line
                    elif "gv" in line.lower() or "giảng viên" in line.lower():
                        gv = re.sub(r"^(GV|Giảng viên)[:\s]*", "", line, flags=re.I)
                    elif "thi" in line.lower(): ghi_chu = line
                
                item = {
                    "d": c_idx + 1,
                    "b": buoi,
                    "t": tiet,
                    "n": ten_mon,
                    "r": phong,
                    "g": gv
                }
                if ghi_chu:
                    item["x"] = ghi_chu
                go_target = map_subject(ten_mon)
                if go_target:
                    item["go"] = go_target
                items.append(item)

    return [{
        "w": week_num,
        "from": from_date,
        "to": to_date,
        "hk": "HK1 · 2026-2027",
        "cls": "Lớp 43E",
        "items": items
    }]

def main():
    url = "https://phanmemdaotao.edu.vn"
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url, timeout=60000, wait_until="networkidle")
        
        # Tự động tìm và chọn đúng Niên học, Học kỳ, Lớp học
        select_by_option_text(page, "2026 - 2027")
        select_by_option_text(page, "1")
        select_by_option_text(page, "43E")
        
        # Bấm nút Tìm kiếm
        page.locator("input[value*='Tìm'], button:has-text('Tìm')").first.click()
        page.wait_for_timeout(3000)
        
        sched_data = parse_table(page)
        
        with open("lich_hoc.json", "w", encoding="utf-8") as f:
            json.dump(sched_data, f, ensure_ascii=False, indent=2)
            
        browser.close()

if __name__ == "__main__":
    main()
