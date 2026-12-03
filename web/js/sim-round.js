(function () {
  "use strict";

  var stepBtn = document.getElementById("simStepBtn");
  if (!stepBtn) return; // slide not present on this page

  var autoBtn = document.getElementById("simAutoBtn");
  var resetBtn = document.getElementById("simResetBtn");
  var eveToggle = document.getElementById("simEveToggle");

  var aliceNeedle = document.getElementById("simAliceNeedle");
  var aliceTag = document.getElementById("simAliceTag");
  var aliceReadout = document.getElementById("simAliceReadout");

  var bobLdrFill = document.getElementById("simLdrFill");
  var bobTag = document.getElementById("simBobTag");
  var bobReadout = document.getElementById("simBobReadout");

  var photon = document.getElementById("simPhoton");
  var eveBadge = document.getElementById("simEveBadge");

  var logBody = document.getElementById("simLogBody");
  var keyBitsEl = document.getElementById("simKeyBits");
  var qberValueEl = document.getElementById("simQberValue");
  var qberFillEl = document.getElementById("simQberFill");
  var verdictEl = document.getElementById("simVerdict");
  var railSteps = document.querySelectorAll("#simRail .rail-step");

  var MAX_QBER_DISPLAY = 50; // bar's visual full-scale, in percent
  var MIN_SAMPLE = 8;

  var CONFIDENT_SAMPLE = 16;

  var roundCount = 0;
  var aliceBits = [];
  var bobBits = [];
  var autoTimer = null;
  var railTimers = [];

  var BASES = ["rect", "diag"];

  function randomBit() {
    return Math.random() < 0.5 ? 0 : 1;
  }

  function randomBasis() {
    return BASES[Math.random() < 0.5 ? 0 : 1];
  }

  function basisSymbol(basis) {
    return basis === "rect" ? "+" : "×";
  }

  function angleFor(basis, bit) {
    if (basis === "rect") return bit === 0 ? 0 : 90;
    return bit === 0 ? 45 : 135;
  }

  function highlightRail() {
    railTimers.forEach(clearTimeout);
    railTimers = [];
    railSteps.forEach(function (el) {
      el.classList.remove("active");
    });
    railSteps.forEach(function (el, i) {
      railTimers.push(
        setTimeout(function () {
          el.classList.add("active");
          if (i > 0) railSteps[i - 1].classList.remove("active");
          if (i === railSteps.length - 1) {
            railTimers.push(
              setTimeout(function () {
                el.classList.remove("active");
              }, 260)
            );
          }
        }, i * 140)
      );
    });
  }

  function runRound() {
    var eveEnabled = eveToggle.checked;

    var aliceBit = randomBit();
    var aliceBasis = randomBasis();
    var aliceAngle = angleFor(aliceBasis, aliceBit);

    aliceNeedle.style.transform = "rotate(" + aliceAngle + "deg)";
    aliceTag.textContent = "θ=" + aliceAngle + "°";
    aliceReadout.textContent =
      "Bit " + aliceBit + " · Basis " + basisSymbol(aliceBasis);

    photon.setAttribute("opacity", "1");
    setTimeout(function () {
      photon.setAttribute("opacity", "0");
    }, 450);

    var sentBasis = aliceBasis;
    var sentBit = aliceBit;
    var sentAngle = aliceAngle;

    if (eveEnabled) {
      eveBadge.classList.add("active");
      var eveBasis = randomBasis();
      var eveBit = eveBasis === aliceBasis ? aliceBit : randomBit();
      sentBasis = eveBasis;
      sentBit = eveBit;
      sentAngle = angleFor(eveBasis, eveBit);
    } else {
      eveBadge.classList.remove("active");
    }

    var bobBasis = randomBasis();
    var bobBit;
    if (bobBasis === sentBasis) {
      bobBit = sentBit;
    } else {
      bobBit = randomBit();
    }

    var diff = Math.abs(angleFor(bobBasis, 0) - sentAngle);
    diff = Math.min(diff, 180 - diff);
    var transmitted = Math.pow(Math.cos((diff * Math.PI) / 180), 2);
    bobLdrFill.setAttribute("width", (48 * transmitted).toFixed(1));

    bobTag.textContent = "θ=" + angleFor(bobBasis, 0) + "°";
    bobReadout.textContent =
      "Bit đo " + bobBit + " · Basis " + basisSymbol(bobBasis);

    var match = aliceBasis === bobBasis;
    if (match) {
      aliceBits.push(aliceBit);
      bobBits.push(bobBit);
    }

    roundCount++;
    appendLogRow(roundCount, aliceBit, bobBit, aliceBasis, bobBasis, match);
    updateMetrics();
    highlightRail();
  }

  function appendLogRow(n, aBit, bBit, aBasis, bBasis, match) {
    var tr = document.createElement("tr");

    var basisText =
      basisSymbol(aBasis) + " / " + basisSymbol(bBasis) + (match ? " ✓" : " ✗");
    var resultText = match ? "Giữ khoá" : "Bỏ qua";
    var resultClass = match ? "kept" : "discarded";

    tr.innerHTML =
      "<td>" + n + "</td>" +
      "<td>" + aBit + "</td>" +
      "<td>" + bBit + "</td>" +
      "<td>" + basisText + "</td>" +
      '<td class="' + resultClass + '">' + resultText + "</td>";

    logBody.appendChild(tr);
    logBody.parentElement.parentElement.scrollTop =
      logBody.parentElement.parentElement.scrollHeight;
  }

  function updateMetrics() {
    var n = aliceBits.length;
    var countEl = document.getElementById("simKeyCount");
    if (countEl) countEl.textContent = n + " bit";

    if (n === 0) {
      keyBitsEl.textContent = "-";
    } else {
      keyBitsEl.textContent = bobBits.join("");
      keyBitsEl.scrollTop = keyBitsEl.scrollHeight;
    }

    if (n < MIN_SAMPLE) {
      qberValueEl.textContent = "-";
      qberFillEl.style.width = "0%";
      verdictEl.className = "verdict idle";
      verdictEl.textContent =
        "Chưa đủ dữ liệu - chạy vài vòng để ước lượng QBER.";
      return;
    }

    var errors = 0;
    for (var i = 0; i < n; i++) {
      if (aliceBits[i] !== bobBits[i]) errors++;
    }
    var qber = (errors / n) * 100;
    var lowConfidence = n < CONFIDENT_SAMPLE;
    var caveat = lowConfidence
      ? " (mới " + n + " bit, nên chạy thêm)"
      : "";

    qberValueEl.innerHTML =
      qber.toFixed(1) +
      '%<span class="m-value-sub"> (' + errors + "/" + n + " bit sai)</span>";
    qberFillEl.style.width =
      Math.min((qber / MAX_QBER_DISPLAY) * 100, 100) + "%";

    if (qber <= 11) {
      verdictEl.className = "verdict safe";
      verdictEl.textContent =
        "An toàn - QBER trong ngưỡng cho phép, không phát hiện dấu hiệu nghe lén." +
        caveat;
    } else {
      verdictEl.className = "verdict danger";
      verdictEl.textContent =
        "Cảnh báo - QBER vượt ngưỡng 11%, nghi ngờ có nghe lén!" + caveat;
    }
  }

  function resetAll() {
    if (autoTimer) {
      clearInterval(autoTimer);
      autoTimer = null;
      setAutoRunningUI(false);
    }
    railTimers.forEach(clearTimeout);
    railTimers = [];
    railSteps.forEach(function (el) {
      el.classList.remove("active");
    });

    roundCount = 0;
    aliceBits = [];
    bobBits = [];

    logBody.innerHTML = "";
    keyBitsEl.textContent = "-";
    var countEl = document.getElementById("simKeyCount");
    if (countEl) countEl.textContent = "0 bit";
    qberValueEl.textContent = "-";
    qberFillEl.style.width = "0%";
    verdictEl.className = "verdict idle";
    verdictEl.textContent = "Chưa đủ dữ liệu - chạy vài vòng để ước lượng QBER.";

    aliceNeedle.style.transform = "rotate(0deg)";
    aliceTag.textContent = "-";
    aliceReadout.textContent = "Sẵn sàng";
    bobLdrFill.setAttribute("width", "0");
    bobTag.textContent = "-";
    bobReadout.textContent = "Sẵn sàng";
    eveBadge.classList.remove("active");
    photon.setAttribute("opacity", "0");
  }

  function setAutoRunningUI(running) {
    stepBtn.disabled = running;
    resetBtn.disabled = running;
    autoBtn.textContent = running ? "Đang chạy… (bấm để dừng)" : "Chạy 24 vòng tự động";
  }

  stepBtn.addEventListener("click", runRound);

  resetBtn.addEventListener("click", resetAll);

  autoBtn.addEventListener("click", function () {
    if (autoTimer) {
      clearInterval(autoTimer);
      autoTimer = null;
      setAutoRunningUI(false);
      return;
    }
    setAutoRunningUI(true);
    var remaining = 24;
    autoTimer = setInterval(function () {
      runRound();
      remaining--;
      if (remaining <= 0) {
        clearInterval(autoTimer);
        autoTimer = null;
        setAutoRunningUI(false);
      }
    }, 260);
  });
})();
