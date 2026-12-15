import { BarcodeDetector, prepareZXingModule } from "barcode-detector/ponyfill";
import lectorWasm from "zxing-wasm/reader/zxing_reader.wasm?url";

export const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

export function activarEscaner(alLeer: (codigo: string) => void) {
  const boton = document.querySelector<HTMLButtonElement>("#abrir-camara");
  const video = document.querySelector<HTMLVideoElement>("#vista-camara");
  const estado = document.querySelector<HTMLElement>("#estado-camara");
  if (!boton || !video || !estado) return;
  prepareZXingModule({ overrides: { locateFile: () => lectorWasm } });
  let flujo: MediaStream | undefined;

  function detener() {
    flujo?.getTracks().forEach((pista) => pista.stop());
    flujo = undefined;
  }

  window.addEventListener("pagehide", detener);
  boton.addEventListener("click", async () => {
    boton.disabled = true;
    try {
      flujo = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: "environment" } },
      });
      video.srcObject = flujo;
      video.hidden = false;
      await video.play();
      estado.textContent = "Buscando el QR del lote…";
      const lector = new BarcodeDetector({ formats: ["qr_code"] });
      while (flujo) {
        const codigos = await lector.detect(video);
        const leido = codigos.find((item) => uuid.test(item.rawValue));
        if (leido) {
          alLeer(leido.rawValue.toLowerCase());
          break;
        }
        await new Promise((esperar) => window.setTimeout(esperar, 180));
      }
    } catch {
      estado.textContent = "La cámara no está disponible. Pega el código para continuar.";
    } finally {
      detener();
      video.hidden = true;
      boton.disabled = false;
    }
  });
}
