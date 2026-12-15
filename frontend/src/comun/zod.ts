import { z } from "zod";

// La CSP no permite eval: sin esto zod 4 prueba new Function() y el navegador reporta una
// violación de script-src aunque zod la capture. Toda isla importa zod desde aquí para que la
// configuración quede aplicada antes de definir cualquier esquema.
z.config({ jitless: true });

export { z };
