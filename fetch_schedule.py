import json
from playwright.sync_api import sync_playwright

def get_schedule():
    url = "https://nln.phanmemdaotao.edu.vn/Pages/Sims/ScheduleOfClass.aspx?pt=4"
    
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url, timeout=60000)
        
        # Chọn các thông số cho lớp 43E (Bạn kiểm tra lại text hiển thị chính xác trên web trường)
        page.select_option("select[id*='NienHoc']", label="2026 - 2027")
        page.wait_for_timeout(1500) # Chờ web trường load lại dropdown
        
        page.select_option("select[id*='HocKy']", label="1")
        page.wait_for_timeout(1500)
        
        # Chọn lớp 43E
        page.select_option("select[id*='Lop']", label="43E")
        page.wait_for_timeout(1500)
        
        # Bấm nút Tìm kiếm
        page.click("input[value='Tìm kiếm']")
        page.wait_for_timeout(3000) # Chờ bảng thời khóa biểu hiện ra
        
        # Lấy toàn bộ nội dung HTML của bảng kết quả
        # (Bạn có thể dùng F12 trên web trường để xem chính xác id của thẻ table chứa TKB)
        table_html = page.locator("table").last.inner_html()
        
        data = {
            "lop": "43E",
            "html_tkb": f"<table border='1'>{table_html}</table>"
        }
        
        with open("lich_hoc.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            
        browser.close()

if __name__ == "__main__":
    get_schedule()
