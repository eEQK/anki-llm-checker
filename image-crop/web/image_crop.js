(function () {
  "use strict";

  let lastImageElement = null;
  let lastImageSrc = "";

  function isImageElement(node) {
    return !!node && node.tagName === "IMG";
  }

  function updateLastFromNode(node) {
    if (!isImageElement(node)) {
      return;
    }
    lastImageElement = node;
    lastImageSrc = node.getAttribute("src") || "";
  }

  function refreshLastImage() {
    if (!isImageElement(lastImageElement)) {
      return;
    }
    const src = lastImageElement.getAttribute("src");
    if (!src) {
      return;
    }
    const separator = src.includes("?") ? "&" : "?";
    const refreshed = `${src}${separator}image_crop_refresh=${Date.now()}`;
    lastImageElement.setAttribute("src", refreshed);
    setTimeout(() => {
      if (isImageElement(lastImageElement)) {
        lastImageElement.setAttribute("src", src);
      }
    }, 50);
  }

  function replaceLastSrc(newFilename) {
    if (!isImageElement(lastImageElement) || !newFilename) {
      return;
    }
    const encoded = encodeURIComponent(newFilename);
    lastImageElement.setAttribute("src", encoded);
    lastImageSrc = encoded;
  }

  function contextListener(event) {
    const target = event.target;
    if (!target) {
      return;
    }
    if (isImageElement(target)) {
      updateLastFromNode(target);
      return;
    }
    if (typeof target.closest === "function") {
      const candidate = target.closest("img");
      if (candidate) {
        updateLastFromNode(candidate);
      }
    }
  }

  function mousedownListener(event) {
    if (event.button !== 2) {
      return;
    }
    contextListener(event);
  }

  document.addEventListener("contextmenu", contextListener, true);
  document.addEventListener("mousedown", mousedownListener, true);

  window.__imageCropGetLastSrc = function () {
    return lastImageSrc || "";
  };

  window.__imageCropReplaceLastSrc = replaceLastSrc;
  window.__imageCropRefreshLastImage = refreshLastImage;
})();
