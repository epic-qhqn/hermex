(function () {
  "use strict";

  var slider = document.getElementById("wrongBitsSlider");
  if (!slider) return; // slide not present on this page

  var origCanvas = document.getElementById("xorOrigCanvas");
  var resultCanvas = document.getElementById("xorResultCanvas");
  var label = document.getElementById("wrongBitsLabel");

  var GRID = 8;

  var PATTERN = [
    1, 1, 0, 0, 0, 0, 1, 1,
    1, 1, 0, 0, 0, 0, 1, 1,
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 1, 1, 0, 0, 0,
    0, 0, 0, 1, 1, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
    1, 1, 0, 0, 0, 0, 1, 1,
    1, 1, 0, 0, 0, 0, 1, 1
  ];

  var LIGHT = "#DCE4F2";
  var DARK =
    getComputedStyle(document.documentElement)
      .getPropertyValue("--accent-deep")
      .trim() || "#1B3A63";

  var order = [];
  for (var i = 0; i < GRID * GRID; i++) order.push(i);
  for (var j = order.length - 1; j > 0; j--) {
    var k = Math.floor(Math.random() * (j + 1));
    var tmp = order[j];
    order[j] = order[k];
    order[k] = tmp;
  }

  function drawGrid(canvas, bits) {
    var ctx = canvas.getContext("2d");
    var cell = canvas.width / GRID;
    for (var r = 0; r < GRID; r++) {
      for (var c = 0; c < GRID; c++) {
        ctx.fillStyle = bits[r * GRID + c] ? DARK : LIGHT;
        ctx.fillRect(c * cell, r * cell, cell, cell);
      }
    }
  }

  function update(n) {
    label.textContent = n;

    drawGrid(origCanvas, PATTERN);

    var flipped = PATTERN.slice();
    for (var i = 0; i < n; i++) {
      var idx = order[i];
      flipped[idx] = flipped[idx] ? 0 : 1;
    }
    drawGrid(resultCanvas, flipped);
  }

  slider.addEventListener("input", function () {
    update(parseInt(slider.value, 10));
  });

  update(parseInt(slider.value, 10));
})();
