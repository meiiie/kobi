const themeButton = document.getElementById('catalog-theme');
const night = document.getElementById('catalog-night');
function theme(dark) {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  themeButton.setAttribute('aria-pressed', String(dark));
  themeButton.textContent = dark ? 'Chế độ sáng' : 'Chế độ đêm';
  night.checked = dark;
}
themeButton.addEventListener('click', () => theme(!night.checked));
night.addEventListener('change', () => theme(night.checked));
document.getElementById('catalog-open').addEventListener('click', () => document.getElementById('catalog-dialog').showModal());
document.getElementById('catalog-hint').addEventListener('click', () => {
  document.getElementById('catalog-feedback').textContent = 'Đã nhận thao tác mẫu. Không có dữ liệu phiên nào thay đổi.';
});
document.getElementById('catalog-pressed').addEventListener('click', event => {
  const pressed = event.currentTarget.getAttribute('aria-pressed') !== 'true';
  event.currentTarget.setAttribute('aria-pressed', String(pressed));
  event.currentTarget.textContent = pressed ? 'Đang chọn vùng' : 'Chọn vùng';
});
