const { chromium } = require('playwright');

(async () => {
  console.log('브라우저를 실행합니다...');
  const browser = await chromium.launch({ 
    headless: false,
    slowMo: 1000
  });
  
  const context = await browser.newContext();
  const page = await context.newPage();
  
  console.log('localhost:3000에 접속합니다...');
  await page.goto('http://localhost:3000/');
  
  // 페이지가 완전히 로드될 때까지 대기
  await page.waitForLoadState('networkidle');
  
  console.log('현재 페이지 제목:', await page.title());
  
  // opacity:0인 요소들을 찾아보기
  const hiddenElements = await page.$$eval('[style*="opacity:0"]', elements => {
    return elements.map(el => ({
      tagName: el.tagName,
      className: el.className,
      style: el.getAttribute('style'),
      textContent: el.textContent?.slice(0, 50) || ''
    }));
  });
  
  console.log('숨겨진 요소들 (opacity:0):', hiddenElements.length, '개');
  hiddenElements.slice(0, 5).forEach((el, i) => {
    console.log(`${i+1}. ${el.tagName}.${el.className}: ${el.textContent}`);
  });
  
  // CSS 파일이 로드되었는지 확인
  const cssLinks = await page.$$eval('link[rel="stylesheet"]', links => {
    return links.map(link => link.href);
  });
  
  console.log('로드된 CSS 파일들:', cssLinks);
  
  // 강제로 모든 opacity:0 요소를 보이게 만들기
  await page.addStyleTag({
    content: `
      * {
        opacity: 1 !important;
        transform: none !important;
      }
      [style*="opacity:0"] {
        opacity: 1 !important;
        transform: none !important;
      }
    `
  });
  
  console.log('CSS 수정을 적용했습니다. 브라우저에서 확인해주세요.');
  console.log('브라우저를 닫으려면 Ctrl+C를 누르세요.');
  
  // 브라우저를 열어놓기
  await page.pause();
  
  await browser.close();
})();
