(function (window) {
  let imgLightbox;
  let lbImg;
  let lbCaption;

  function openLightbox(src, caption) {
    if (!imgLightbox || !lbImg) return;
    lbImg.src = src;
    lbImg.alt = caption || '';
    if (lbCaption) {
      lbCaption.textContent = caption || '';
    }
    imgLightbox.classList.add('open');

    if (window.HermexAudio && typeof window.HermexAudio.playLightboxSound === 'function') {
      window.HermexAudio.playLightboxSound(true);
    }
  }

  function closeLightbox() {
    if (!imgLightbox || !lbImg || !imgLightbox.classList.contains('open')) return;
    imgLightbox.classList.remove('open');
    lbImg.src = '';

    if (window.HermexAudio && typeof window.HermexAudio.playLightboxSound === 'function') {
      window.HermexAudio.playLightboxSound(false);
    }
  }

  function initLightbox() {
    imgLightbox = document.getElementById('imgLightbox');
    lbImg = document.getElementById('lbImg');
    lbCaption = document.getElementById('lbCaption');
    const lbClose = document.getElementById('lbClose');

    document.querySelectorAll('.xor-frame[data-lightbox="true"], .wiring-frame[data-lightbox="true"]').forEach((frame) => {
      frame.addEventListener('click', () => {
        const img = frame.querySelector('img');
        if (img) {
          openLightbox(img.src, frame.getAttribute('data-caption'));
        }
      });
    });

    if (lbClose) {
      lbClose.addEventListener('click', closeLightbox);
    }

    if (imgLightbox) {
      imgLightbox.addEventListener('click', (e) => {
        if (e.target === imgLightbox) {
          closeLightbox();
        }
      });
    }

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && imgLightbox && imgLightbox.classList.contains('open')) {
        closeLightbox();
      }
    });
  }

  window.initLightbox = initLightbox;
  window.openLightbox = openLightbox;
  window.closeLightbox = closeLightbox;
})(window);
