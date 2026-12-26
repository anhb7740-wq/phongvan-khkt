// Dán link máy chủ Apps Script (kết thúc bằng /exec) vào giữa hai dấu nháy
window.VET = { api: 'https://script.google.com/macros/s/AKfycbwNgtw6V5TdkpkRuHwYjpwRfO09PkFmF8UR_b-jJ56xlb9_-8U62_0kFqUU2enCsVC8/exec' };

// Dòng chữ chạy ngang đầu trang. Muốn đổi tên thì sửa giữa hai dấu nháy, để trống '' là tắt
window.CHU_CHAY = '★ Mr. Tân Trần Ngọc – Xuân Phú lower secondary school ★';

(function () {
  var chu = window.CHU_CHAY, app = document.getElementById('app');
  if (!chu || !app) return;
  var st = document.createElement('style');
  st.textContent = '.chuchay{overflow:hidden;white-space:nowrap;background:#fff3c4;padding:4px 0}' +
    '.chuchay span{display:inline-block;padding-left:100%;font-weight:800;font-size:16px;color:#d50000;animation:chuchay 14s linear infinite}' +
    '@keyframes chuchay{to{transform:translateX(-100%)}}@media print{.chuchay{display:none}}';
  document.head.appendChild(st);
  var d = document.createElement('div'), s = document.createElement('span');
  d.className = 'chuchay';
  s.textContent = chu;
  d.appendChild(s);
  document.body.insertBefore(d, app);
})();
