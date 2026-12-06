(function (window) {
  let current = 0;
  let slides = [];
  let mainCount = 0;
  function isBackup(el) { return /Dự phòng/.test(el.getAttribute('data-section') || ''); }

  function initDeck() {
    slides = Array.from(document.querySelectorAll('.slide'));
    if (slides.length === 0) return;

    // Tong so slide tinh tu noi dung that, khong phu thuoc so ghi san trong HTML
    const countEl = document.getElementById('slideCount');
    mainCount = slides.filter(function (x) { return !isBackup(x); }).length;
    if (countEl) countEl.textContent = 'SLIDE 01 / ' + mainCount;

    goTo(0, false); // Không phát âm thanh ở lần tải trang đầu tiên

    const nextBtn = document.getElementById('nextBtn');
    const prevBtn = document.getElementById('prevBtn');

    if (nextBtn) {
      nextBtn.addEventListener('click', () => {
        if (window.HermexAudio && typeof window.HermexAudio.playClickSound === 'function') {
          window.HermexAudio.playClickSound();
        }
        step(1);
      });
    }
    if (prevBtn) {
      prevBtn.addEventListener('click', () => {
        if (window.HermexAudio && typeof window.HermexAudio.playClickSound === 'function') {
          window.HermexAudio.playClickSound();
        }
        step(-1);
      });
    }

    document.addEventListener('keydown', (e) => {

      const lightbox = document.getElementById('imgLightbox');
      if (lightbox && lightbox.classList.contains('open')) return;

      if (e.key === 'ArrowRight' || e.key === ' ' || e.key === 'PageDown') {
        e.preventDefault();
        step(1);
      }
      if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
        e.preventDefault();
        step(-1);
      }
    });
  }

  function step(dir) {
    var s = slides[current];
    if (s && s.hermexStep && s.hermexStep(dir)) return;
    goTo(current + dir);
  }

  function goTo(i, playSound = true) {
    if (i < 0 || i >= slides.length || (i === current && slides[current].classList.contains('active'))) return;

    if (slides[current]) {
      slides[current].classList.remove('active');
    }

    current = i;
    slides[current].classList.add('active');

    if (playSound && window.HermexAudio && typeof window.HermexAudio.playSlideSound === 'function') {
      window.HermexAudio.playSlideSound();
    }

    const slideCountEl = document.getElementById('slideCount');
    const backup = isBackup(slides[current]);
    const total = backup ? slides.length - mainCount : mainCount;
    const pos = backup ? current + 1 - mainCount : current + 1;
    if (slideCountEl) {
      slideCountEl.textContent = (backup ? 'DỰ PHÒNG ' : 'SLIDE ') + String(pos).padStart(2, '0') + ' / ' + total;
    }

    const progressFillEl = document.getElementById('progressFill');
    if (progressFillEl) {
      progressFillEl.style.width = (pos / total * 100) + '%';
    }

    document.dispatchEvent(new CustomEvent('hermex:slide', { detail: { index: current } }));

    if (playSound) {
      var kh = document.querySelector('.kbd-hint');
      if (kh) kh.classList.add('hide');
    }

    const hint = slides[current].getAttribute('data-section') || '';
    const sectionHintEl = document.getElementById('sectionHint');
    if (sectionHintEl) {
      sectionHintEl.textContent = hint;
    }
  }

  window.initDeck = initDeck;
  window.goTo = goTo;
  window.getCurrentSlide = () => current;
  window.getTotalSlides = () => slides.length;
})(window);
