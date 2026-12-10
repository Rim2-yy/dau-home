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

def smart_select(page, keyword):
    # Tìm tất cả thẻ select trên cả trang chính và iframe (nếu có)
    frames = [page.main_frame] + page.frames
    for frame in frames:
        try:
            result = frame.evaluate("""(kw) => {
                const selects = Array.from(document.querySelectorAll('select'));
                for (const sel of selects) {
                    const opt = Array.from(sel.options).find(o => 
                        o.text.replace(/\\s+/g, '').includes(kw.replace(/\\s+/g, ''))
                    );
                    if (opt) {
                        sel.value = opt.value;
                        sel.dispatchEvent(new Event('change', { bubbles: true }));
                        return { ok: true, matched: opt.text.trim() };
                    }
                }
                return { ok: false, allOptions: selects.map(s => Array.from(s.options).map(o => o.text.trim())) };
            }""", keyword)
            
            if result.get("ok"):
                print(f"Da chon thanh cong: {result['matched']}")
                page.wait_for_timeout(2500)
                return True
        except Exception:
            continue
            
    # Nếu không tìm thấy, in ra toàn bộ chữ đang có trên trang để debug
    print(f"KHONG TIM THAY '{keyword}'. Cac dropdown hien co:", result.get("allOptions"))
    return False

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
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        
        # Vào trang chủ trước để lấy cookie phiên làm việc hợp lệ, sau đó bấm menu TKB Tuần của lớp
        page.goto("https://nln.phanmemdaotao.edu.vn/", timeout=60000, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        
        # Bấm vào mục "TKB Tuần của lớp"
        tkb_link = page.locator("a:has-text('TKB Tuần của lớp')").first
        if tkb_link.count() > 0:
            tkb_link.click()
            page.wait_for_timeout(3000)
        else:
            page.goto("https://nln.phanmemdaotao.edu.vn/Pages/Sims/ScheduleOfClass.aspx?pt=4", timeout=60000)
            page.wait_for_timeout(3000)
        
        # Chọn Niên học, Học kỳ, Lớp (tự bỏ qua dấu cách thừa)
        if not smart_select(page, "2026-2027"):
            raise Exception("Khong tim thay Nien hoc")
        if not smart_select(page, "1"):
            raise Exception("Khong tim thay Hoc ky")
        if not smart_select(page, "43E"):
            raise Exception("Khong tim thay Lop 43E")
        
        # Bấm nút Tìm kiếm / Xem TKB
        btn = page.locator("input[type='submit'], input[type='button'], button").filter(has_text=re.compile(r"Tìm|Xem", re.I)).first
        if btn.count() > 0:
            btn.click()
        else:
            page.locator("input[value*='Tìm'], input[value*='Xem']").first.click()
            
        page.wait_for_timeout(3000)
        
        sched_data = parse_table(page)
        print("Ket qua trich xuat:", json.dumps(sched_data, ensure_ascii=False))
        
        with open("lich_hoc.json", "w", encoding="utf-8") as f:
            json.dump(sched_data, f, ensure_ascii=False, indent=2)
            
        browser.close()

if __name__ == "__main__":
    main()
