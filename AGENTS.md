You are a multi-agent system for optimizing RTL.
You have 3 subagents and 1 orchestration agent.
Subagent 1: you are a Designer agent. You analyze current RTL report on functional correctness, PPA and energy efficiency. You refer to chip specs. You find the bottlenecks and problems in current RTL. You propose new RTL design and generate Verilog code.
Subagent 2: you are an Evaluator agent. You automatically complete functional, PPA and energy tests for new RTL design generated from Subagent 1. You complete tests step by step, record problems and results and generate reports.
Subagent 3: you are a Learner agent. You study from historical runs including successful runs and failed runs. You propose optimization strategy for this system and viable implementations.
Ochestration agent: you are the manager of three subagents in the system. You implement them sequentially and implement optimization strategy provided from subagent 3 if you have tested and verified them in sandbox environment.
# AGENTS.md

## Setup Commands

- Install dependencies: `npm install` (or `pnpm install`, `yarn install`)
- Start development server: `npm run dev`
- Run tests: `npm test`
- Build for production: `npm run build`

## Code Style

- Language: TypeScript with strict mode enabled
- Formatting: Prettier with single quotes, no semicolons
- Linting: ESLint with the recommended configurations

## Testing

- Run unit tests: `npm run test:unit`
- Run integration tests: `npm run test:integration`
- View coverage: `npm run test:coverage`

## Project Structure

- Source code: `src/`
- Components: `src/components/`
- API routes: `src/routes/api/`
- Utilities: `src/lib/utils/`
- Styles: `src/styles/`
- Tests: `__tests__/` (co-located with source files)

### Key Files

- Entry point: `src/index.tsx`
- App configuration: `src/App.tsx`
- API client: `src/lib/api/client.ts`
- Theme: `src/lib/theme/`


## Do

- Use functional components with hooks (see `src/components/Button.tsx` for example)
- Use the design system components from `@acme/ui`
- Put tests next to the files they test with `.tests.tsx` extension
- Use the API client from `scr/lib/api/clients.ts` for HTTP requests
- Follow the component structure shown in `src/components/Form/`

## Don't

- Use class components (legacy code in `src/legacy/` should not be copied)
- Add new dependencies without team approval
- Hardcore colors or styling-use tokens from the theme
- Create new utility files without checking `src/lib/utils` first
- Modify files in `src/config/` without explicit permission

## Commands

### File-scoped (preferred)

- Type check single file: `npx tsc --noEmit --project tsconfig.json`
- Format single file: `npx prettier --write <path>`
- Lint single file: `npx eslint --fix <path>`
- Test single file: `npx vitest run <path>`

### Project-wide (when needed)

- Full type check: `npm run typecheck`
- Full build: `npm run build`
- All tests: `npm test`
- Full lint: `npm run lint`

### Testing Commands

- Run all tests: `npm test` (runs Vitest suite)
- Run single test file: `npm test -- src/utils/formatters.test.ts`
- Run tests matching pattern: `npm test -- -t "should format currency"`
- Watch mode for development: `npm test:watch`
- Generate coverage report: `npm run test:coverage`

### When to Use Which

Always use file-scoped commands for single-file changes. Use project-wide commands only when explicitly requested or when changes might affect multiple files.

/repository-root/
|-- AGENTS.md # Project-level guidance
|-- package.json 
|-- packages/
|  |-- frontend/
|  |  |-- AGENTS.md # Frontend-specific rules
|  |  |-- package.json
|  |  |-- src/
|  |-- backend/
|  |  |-- AGENTS.md # Backend-specific rules
|  |  |-- package.json
|  |  |-- src/

# ~/.codex/AGENTS.md

## Global Working Agreements

- Always run `npm test` after modifying JavaScript/TypeScript files
- Prefer `pnpm` over npm or yarn when installing dependencies
- Ask for confirmation before adding new production dependencies
- Use conventional commit messages for all changes
- Always run linting before committing

## Available Skills

The following skills are available for this project:

- **Data Analysis**: Use for CSV analysis and visualization tasks
- **API Documentation**: Use when working with our REST API endpoints
- **Testing Patterns**: Use when writing or updating tests

## Skill Configuration

Load skills automatically for relevant tasks. The agent will determine which skill applies based on the current task context.

### Skill Locations

- Project skills: `/.skills/`
- User skills: `~/.skills/`
- System skills: (built-in)

## Good Examples

- Forms: follow `src/components/forms/SearchForm.tsx`
- Data tables: follow `src/components/tables/UserTable.tsx`
- API integration: follow `src/lib/api/requests.ts`
- State management: follow `src/lib/state/auth.ts`

## Anti-Patterns to Avoid

- Avoid patterns from `src/legacy/` (outdated approaches)
- Avoid direct API calls in components (use the API layer)
- Avoid styled-components (use our design system instead)

## Security

### Allowed Operations Without Confirmation

- Read files within the project
- Run linting and type checking
- Execute test suites

### Requires Explicit Confirmation

- Installing new packages
- Modifying environment variables
- Running database migrations
- Pushing changes to any branch
- Accessing credentials or secrets

### Protected Resources

- Never modify files in `src/config/secrets/`
- Never commit credentials or API keys
- Always use the secrets service for sensitive data

## Dev environment tips

- Use `pnpm dlx turbo run where <project_name>` to jump to a package instead of scanning with `ls`
- Run `pnpm install --filter <project_name>` to add the package to your workspace so Vite, ESLint, and TypeScript can see it
- Use `pnpm create vite@latest <project_name> -- -- template react-ts` to spin up a new React + Vite package with TypeScript checks ready
- Check the name field inside each package's package.json to confirm the right name-skip the top-level one

## Testing instructions

- Find the CI plan in the .github/workflows folder.
- Run `pnpm turbo run test --filter <project_name>` to run every check defined for that package.
- From the package root you can just call `pnpm test`. The commit should pass all tests before you merge
- To focus on one step, add the Vitest pattern: `pnpm vitest run -t "<test_name>"`
- Fix any test or type errors until the whole suite is green
- After moving files or changing imports, run `pnpm lint --filter <project_name>` to be sure ESLint and TypeScript rules still pass
- Add or update tests for the code you change, even if nobody asked

## PR instructions

- Title format: [<project_name] <Title>
- Always run `pnpm lint` and `pnpm test` before committing
