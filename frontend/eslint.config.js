import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'
import tseslint from 'typescript-eslint'
import { defineConfig, globalIgnores } from 'eslint/config'
import boundaries from './eslint.boundaries.js'

export default defineConfig([
  globalIgnores(['dist', 'src/globals/ts/types/api.gen.ts', 'e2e/.tmp', 'test-results', 'playwright-report']),
  {
    files: ['**/*.{ts,tsx}'],
    extends: [
      js.configs.recommended,
      tseslint.configs.recommended,
      reactHooks.configs.flat['recommended-latest'],
      reactRefresh.configs.vite,
    ],
    languageOptions: {
      ecmaVersion: 2020,
      globals: globals.browser,
    },
  },
  {
    // A context file holds the Provider and its use<Thing>() hook.
    files: ['src/contexts/**/*.{ts,tsx}'],
    rules: {
      'react-refresh/only-export-components': 'off',
    },
  },
  {
    // Playwright specs: plain Node code with a `use` callback, not React.
    files: ['e2e/**/*.ts'],
    rules: {
      'react-hooks/rules-of-hooks': 'off',
      'no-empty-pattern': 'off',
    },
  },
  ...boundaries,
  {
    files: ['**/*.{test,spec}.{ts,tsx}', 'src/testing/**/*.{ts,tsx}', 'e2e/**/*.ts'],
    rules: {
      'no-restricted-syntax': ['error', {
        selector: 'CallExpression[callee.name="setTimeout"], CallExpression[callee.property.name="setTimeout"]:not([callee.object.name="test"]), CallExpression[callee.property.value="setTimeout"]',
        message: 'Wait for the result or advance a fake clock instead of sleeping.',
      }],
    },
  },
])
