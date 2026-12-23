# Xưởng Nhạc

App Windows xử lý nhạc hàng loạt: đổi sang MP3 320k / WAV / M4A, gắn tên ca sĩ, album, ảnh bìa, và nhớ bài đã làm.

## Chạy
1. Cài Python 3.10 trở lên từ python.org.
2. Bấm đúp `chay_app.bat` (lần đầu cần mạng để cài thư viện).

Muốn có file `.exe`: bấm đúp `dong_goi_exe.bat`, kết quả ở `dist\XuongNhac\`. Khi chép sang máy khác phải chép cả thư mục.

## Dùng
1. Dán link Suno, bấm **Mở trang bài hát**, rồi tự bấm Download trên trang Suno.
2. App tự nhận file mới trong thư mục Downloads. Có thể thêm file hoặc thư mục bằng tay.
3. Chọn bài, định dạng, ảnh bìa rồi bấm **Xuất**. File gốc không bị sửa.

App không tải nhạc trực tiếp từ Suno và không giải mã luồng phát.

## Kiểm thử
`python -m unittest`
