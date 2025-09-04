const { chromium } = require('playwright');

(async () => {
  console.log('브라우저를 실행하여 디자인 상태를 확인합니다...');
  const browser = await chromium.launch({ 
    headless: false,
    slowMo: 500
  });
  
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 }
  });
  const page = await context.newPage();
  
  console.log('localhost:3001에 접속합니다...');
  await page.goto('http://localhost:3001');
  await page.waitForLoadState('networkidle');
  
  // CSS가 실제로 로드되었는지 확인
  const cssStatus = await page.evaluate(() => {
    const links = Array.from(document.querySelectorAll('link[rel="stylesheet"]'));
    return links.map(link => ({
      href: link.href,
      loaded: link.sheet !== null
    }));
  });
  
  console.log('CSS 로드 상태:', cssStatus);
  
  // Tailwind 클래스들이 실제로 적용되었는지 확인
  const elementStyles = await page.evaluate(() => {
    const elements = [
      document.querySelector('aside'), // 사이드바
      document.querySelector('header'), // 헤더
      document.querySelector('h1'), // 메인 제목
      document.querySelector('button'), // 버튼들
    ];
    
    return elements.map((el, idx) => {
      if (!el) return null;
      const computed = window.getComputedStyle(el);
      return {
        element: ['sidebar', 'header', 'title', 'button'][idx],
        backgroundColor: computed.backgroundColor,
        color: computed.color,
        padding: computed.padding,
        border: computed.border,
        borderRadius: computed.borderRadius,
        className: el.className
      };
    }).filter(Boolean);
  });
  
  console.log('요소별 스타일 상태:');
  elementStyles.forEach(style => {
    console.log(`${style.element}:`, {
      bg: style.backgroundColor,
      color: style.color,
      padding: style.padding,
      border: style.border,
      className: style.className.slice(0, 100)
    });
  });
  
  // 전체 페이지 스크린샷
  await page.screenshot({ 
    path: '/home/ptyoung/work/sdc/design_check.png', 
    fullPage: true 
  });
  console.log('전체 페이지 스크린샷 저장: design_check.png');
  
  // 개발자 도구에서 CSS 오류 확인
  const cssErrors = await page.evaluate(() => {
    const errors = [];
    // CSS 로드 실패 확인
    const links = document.querySelectorAll('link[rel="stylesheet"]');
    links.forEach(link => {
      if (!link.sheet) {
        errors.push(`CSS 로드 실패: ${link.href}`);
      }
    });
    return errors;
  });
  
  if (cssErrors.length > 0) {
    console.log('CSS 오류:', cssErrors);
  } else {
    console.log('CSS 오류 없음');
  }
  
  console.log('브라우저를 5초 후 자동 종료합니다...');
  await page.waitForTimeout(5000);
  
  await browser.close();
})();
