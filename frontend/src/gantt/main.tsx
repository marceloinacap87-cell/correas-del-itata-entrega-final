// Entrada de la isla del Gantt. Los estilos de frappe-gantt y los de la isla salen a un archivo
// CSS servido desde 'self', como exige la CSP (style-src 'self').
import "./gantt.css";
import { montarGantt } from "./montar";

montarGantt();
