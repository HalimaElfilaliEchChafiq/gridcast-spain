import jsxA11y from 'eslint-plugin-jsx-a11y';
import reactHooks from 'eslint-plugin-react-hooks';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  {
    ignores: [
      'dist',
      'dist-static',
      'storybook-static',
      'src/lib/schema.d.ts',
      '*.config.js',
      'scripts',
    ],
  },
  ...tseslint.configs.strictTypeChecked,
  { languageOptions: { parserOptions: { projectService: true } } },
  reactHooks.configs.flat.recommended,
  jsxA11y.flatConfigs.strict,
  {
    rules: {
      '@typescript-eslint/restrict-template-expressions': ['error', { allowNumber: true }],
      'no-restricted-syntax': [
        'error',
        {
          selector: 'Literal[value=/^#[0-9a-fA-F]{3,8}$/]',
          message: 'Colours live in src/styles/tokens.css.',
        },
      ],
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            { group: ['*icons*', '@phosphor*', '@tabler*'], message: 'Use lucide-react.' },
          ],
        },
      ],
    },
  },
);
