const { chromium } = require('playwright');

(async () => {
  console.log('브라우저를 실행합니다...');
  const browser = await chromium.launch({ 
    headless: false,
    slowMo: 500
  });
  
  const context = await browser.newContext();
  const page = await context.newPage();
  
  console.log('localhost:3000에 접속합니다...');
  await page.goto('http://localhost:3000/');
  await page.waitForLoadState('networkidle');
  
  // 실제로 보이는 텍스트들을 확인
  const visibleText = await page.locator('body').innerText();
  console.log('현재 보이는 텍스트 길이:', visibleText.length);
  console.log('첫 200자:', visibleText.slice(0, 200));
  
  // 사이드바의 '대화 목록' 텍스트가 보이는지 확인
  const sidebarTitle = await page.locator('h2:has-text("대화 목록")').isVisible();
  console.log('사이드바 제목 "대화 목록"이 보이는가?', sidebarTitle);
  
  // 환영 메시지가 보이는지 확인  
  const welcomeMessage = await page.locator('h1:has-text("SDC에 오신 것을 환영합니다")').isVisible();
  console.log('환영 메시지가 보이는가?', welcomeMessage);
  
  // 스크린샷 찍기
  await page.screenshot({ path: '/home/ptyoung/work/sdc/debug_screenshot.png', fullPage: true });
  console.log('스크린샷을 저장했습니다: debug_screenshot.png');
  
  await browser.close();
})();
