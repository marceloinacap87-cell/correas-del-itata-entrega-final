// Entrada del encabezado y pie comunes y del sitio público (HU-65, HU-78). Lo carga base.html
// en todas las páginas. Todo es mejora progresiva: sin JavaScript el menú queda abierto, los
// filtros del catálogo son enlaces (?categoria=slug) y el video de portada muestra su póster.
import "./publico.css";
import { iniciarPantallaInicial } from "./pantalla_inicial.ts";
import { iniciarPreguntas } from "./preguntas.ts";
import {
  iniciarFiltros,
  iniciarImprimir,
  iniciarMenu,
  iniciarMenuAgrupado,
  iniciarScroll,
  iniciarVideoPortada,
  iniciarVistaPreviaTienda,
} from "./sitio.ts";

document.documentElement.classList.add("js");
iniciarMenu(document);
iniciarMenuAgrupado(document);
iniciarScroll(document, window);
iniciarFiltros(document, window);
iniciarPantallaInicial(document, window);
iniciarVideoPortada(document, window);
iniciarPreguntas(document, window);
iniciarVistaPreviaTienda(document);
iniciarImprimir(document, window);
