// 지금 보고 있는 화면의 메뉴를 다시 누르면 첫 번째 탭으로 돌아감 (화면을 새로 읽지 않아 입력하던 내용은 그대로)
document.addEventListener("click", function (e) {
  var a = e.target.closest && e.target.closest(".navbar-holy a.nav-link[href]");
  if (!a || a.pathname !== window.location.pathname) return;
  var first = document.querySelector(".page .nav-tabs .nav-link");
  if (first && !first.classList.contains("active")) first.click();
}, true);
