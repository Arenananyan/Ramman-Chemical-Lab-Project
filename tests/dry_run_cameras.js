// Virtual MediaDevices for the isolated dry-run origin.
(() => {
  const cameras = ["first", "second"].map(side => ({
    deviceId: side, kind: "videoinput", label: "Synthetic camera · " + side
  }));
  const devices = Object.assign(new EventTarget(), {
    enumerateDevices: async () => cameras,
    getUserMedia: async ({video}) => {
      const camera = cameras.find(item => item.deviceId === video?.deviceId?.exact) || cameras[0];
      const image = new Image();
      image.src = "/dry-run/" + camera.deviceId + ".png";
      await image.decode();
      const canvas = document.createElement("canvas");
      canvas.width = video?.width?.exact || image.width;
      canvas.height = video?.height?.exact || image.height;
      const ctx = canvas.getContext("2d");
      const draw = () => ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      draw();
      const stream = canvas.captureStream(12);
      const timer = setInterval(() => {
        if (stream.active) draw();
        else clearInterval(timer);
      }, 80);
      return stream;
    }
  });
  Object.defineProperty(navigator, "mediaDevices", {value: devices});
  window.addEventListener("DOMContentLoaded", () => {
    document.getElementById("dry-capture-pose").addEventListener("click", () => {
      const input = document.getElementById("chat-input");
      if (document.getElementById("send").disabled || input.value.trim()) return;
      input.value = "move 100 222.94 200 5";
      document.getElementById("chat-form").requestSubmit();
    });
    const mode = document.getElementById("experiment-mode");
    const printer = mode.querySelector('[value="printer"]');
    function selectPrinter() {
      if (printer.disabled) return;
      observer.disconnect();
      mode.value = "printer";
      mode.dispatchEvent(new Event("change"));
      mode.disabled = true;
    }
    const observer = new MutationObserver(selectPrinter);
    observer.observe(printer, {attributes: true, attributeFilter: ["disabled"]});
    selectPrinter();
  });
})();
