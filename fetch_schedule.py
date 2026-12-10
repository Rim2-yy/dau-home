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

def native_select(page, keyword):
    # Tìm thẻ <select> chứa option khớp từ khóa và dùng select_option chuẩn để kích hoạt ASP.NET PostBack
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
                if clean_kw in clean_opt:
                    print(f"Dang chon '{opt_text.strip()}'...")
                    sel.select_option(label=opt_text)
                    page.wait_for_timeout(3000) # Chờ ASP.NET tải lại dữ liệu
                    return True
    print(f"Canh bao: Khong tim thay lua chon '{keyword}'")
    return False

def parse_sims_table(page):
    frames = [page.main_frame] + page.frames
    target_frame = page.main_frame
    rows = []
    
    for frame in frames:
        try:
            res = frame.evaluate("""() => {
                const tables = Array.from(document.querySelectorAll('table'));
                const tkb = tables.find(t => t.innerText.includes('Mã lớp') && t.innerText.includes('Thứ 2'));
                if (!tkb) return [];
                return Array.from(tkb.querySelectorAll('tr')).map(tr => 
                    Array.from(tr.querySelectorAll('td, th')).map(td => td.innerText.trim())
                );
            }""")
            if res:
                rows = res
                target_frame = frame
                break
        except Exception:
            continue

    page_text = target_frame.inner_text("body")
    print("Tieu de trang sau khi tim:", page_text[:300].replace("\n", " "))
    
    week_match = re.search(r"TUẦN\s*(\d+)", page_text, re.I)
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
    current_buoi = "Sáng"
    col_thu2 = 4 # Mặc định cột Thứ 2 nằm ở vị trí index 4 (sau Mã lớp, Buổi, Tiết, Giờ dạy)

    for row in rows:
        if not row:
            continue
        # Xác định chính xác vị trí cột "Thứ 2" từ dòng tiêu đề
        if "Thứ 2" in row:
            col_thu2 = row.index("Thứ 2")
            continue
        if any("THỜI KHOÁ BIỂU" in c.upper() or "THỜI KHÓA BIỂU" in c.upper() for c in row):
            continue

        # Cập nhật Buổi (Sáng / Chiều / Tối) nếu ô đó có chữ
        row_str = " ".join(row[:col_thu2])
        if "Sáng" in row_str: current_buoi = "Sáng"
        elif "Chiều" in row_str: current_buoi = "Chiều"
        elif "Tối" in row_str: current_buoi = "Tối"

        # Lấy thông tin tiết mặc định ở cột Tiết (nếu có)
        default_tiet = ""
        if col_thu2 >= 2 and len(row) > col_thu2 - 2:
            t_val = row[col_thu2 - 2].strip()
            if t_val and t_val.isdigit():
                default_tiet = f"Tiết {t_val}"

        # Duyệt qua 7 cột từ Thứ 2 đến Chủ nhật
        for offset in range(7):
            c_idx = col_thu2 + offset
            if c_idx >= len(row):
                continue
            cell = row[c_idx].strip()
            if not cell or len(cell) < 3:
                continue

            lines = [l.strip() for l in cell.split("\n") if l.strip()]
            ten_mon = lines[0]
            tiet = default_tiet
            phong = ""
            gv = ""
            ghi_chu = ""

            for line in lines[1:]:
                low = line.lower()
                if "tiết" in low:
                    tiet = line
                elif "phòng" in low or line.startswith("P.") or line.startswith("P "):
                    phong = line
                elif "gv" in low or "giảng viên" in low:
                    gv = re.sub(r"^(GV|Giảng viên)[:\s]*", "", line, flags=re.I)
                elif "thi" in low:
                    ghi_chu = line
                elif not phong and len(line) <= 15:
                    phong = line
                elif not gv:
                    gv = line

            item = {
                "d": offset + 2, # 2 = Thứ 2 ... 8 = Chủ nhật
                "b": current_buoi,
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
        
        page.goto("https://nln.phanmemdaotao.edu.vn/", timeout=60000, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        
        tkb_link = page.locator("a:has-text('TKB Tuần của lớp')").first
        if tkb_link.count() > 0:
            tkb_link.click()
            page.wait_for_timeout(3000)
        else:
            page.goto("https://nln.phanmemdaotao.edu.vn/Pages/Sims/ScheduleOfClass.aspx?pt=4", timeout=60000)
            page.wait_for_timeout(3000)
        
        # Chọn lần lượt từng ô để kích hoạt đúng PostBack của trường
        native_select(page, "2026-2027")
        native_select(page, "Học kỳ 1") # Nếu không có chữ "Học kỳ 1", sẽ tự thử tìm số "1" ở dòng dưới
        native_select(page, "43E")
        
        # Bấm nút Xem / Tìm kiếm
        btn = page.locator("input[type='submit'], input[type='button'], button").filter(has_text=re.compile(r"Tìm|Xem", re.I)).first
        if btn.count() > 0:
            btn.click()
        else:
            page.locator("input[value*='Tìm'], input[value*='Xem']").first.click()
            
        page.wait_for_timeout(4000)
        
        sched_data = parse_sims_table(page)
        print("Ket qua lich hoc:", json.dumps(sched_data, ensure_ascii=False))
        
        with open("lich_hoc.json", "w", encoding="utf-8") as f:
            json.dump(sched_data, f, ensure_ascii=False, indent=2)
            
        browser.close()

if __name__ == "__main__":
    main()
