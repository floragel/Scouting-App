/* Optional page translation through Google Translate.
 * The external script is only loaded when a non-English language was chosen,
 * so English users never download it. The picker lives in the navigation. */
(function () {
  'use strict';
  const LANGS = { en: 'English', fr: 'Français', es: 'Español', 'zh-CN': '中文', hi: 'हिन्दी', ar: 'العربية', ru: 'Русский' };
  window.SCOUT_LANGS = LANGS;

  function getCookie(name) {
    const m = document.cookie.match(new RegExp('(?:^|; )' + name.replace(/[.$?*|{}()[\]\\/+^]/g, '\\$&') + '=([^;]*)'));
    return m ? decodeURIComponent(m[1]) : null;
  }
  function setCookie(name, value, days, domain) {
    const exp = new Date(Date.now() + days * 864e5).toUTCString();
    document.cookie = name + '=' + value + '; expires=' + exp + '; path=/' + (domain ? '; domain=' + domain : '') + '; SameSite=Lax';
  }

  const cookie = getCookie('googtrans');
  const current = cookie ? cookie.split('/').pop() : 'en';
  window.currentLanguage = LANGS[current] ? current : 'en';

  window.changeLanguage = function (code) {
    if (!LANGS[code]) return;
    if (code === 'en') {
      setCookie('googtrans', '', -1);
      setCookie('googtrans', '', -1, location.hostname);
    } else {
      setCookie('googtrans', '/en/' + code, 30);
      setCookie('googtrans', '/en/' + code, 30, location.hostname);
    }
    location.reload();
  };

  if (window.currentLanguage !== 'en') {
    window.googleTranslateElementInit = function () {
      /* global google */
      new google.translate.TranslateElement({ pageLanguage: 'en', autoDisplay: false }, 'google_translate_element');
    };
    document.addEventListener('DOMContentLoaded', () => {
      const holder = document.createElement('div');
      holder.id = 'google_translate_element';
      document.body.appendChild(holder);
      document.querySelectorAll('.material-symbols-outlined').forEach((i) => i.classList.add('notranslate'));
      const s = document.createElement('script');
      s.src = 'https://translate.google.com/translate_a/element.js?cb=googleTranslateElementInit';
      document.head.appendChild(s);
    });
  }
})();
