// ESLint de las islas React (TypeScript). react-hooks valida las reglas de los hooks;
// consistent-type-imports acompaña a verbatimModuleSyntax: true de tsconfig.json, que
// exige escribir "import type" para lo que solo es un tipo.
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

export default tseslint.config(
  { ignores: ["node_modules/", "dist/", "coverage/"] },
  ...tseslint.configs.recommended,
  reactHooks.configs.flat["recommended-latest"],
  {
    files: ["**/*.{ts,tsx}"],
    rules: {
      "@typescript-eslint/consistent-type-imports": "error",
    },
  },
);
