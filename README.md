# Artemis - MLOps Login Frontend

A minimal, blue-themed Svelte login UI with Google OAuth and JWT support. Frontend-only for now; ready to integrate with FastAPI backend.

## Tech Stack

- **Frontend**: Svelte 5 + TypeScript
- **Build**: Vite
- **Auth**: Google OAuth + JWT (backend integration ready)
- **DB**: SQLite (backend)
- **Backend**: FastAPI (to be added)

## Setup

```bash
npm install
npm run dev      # Start dev server on http://localhost:5173
npm run build    # Build for production
npm run preview  # Preview the production build
```

## Project Structure

```
.
├── src/
│   ├── App.svelte        # Main login component
│   ├── app.css           # Global styling
│   └── main.ts           # Svelte bootstrap entry
├── index.html            # HTML entry point
├── vite.config.ts        # Vite configuration
├── tsconfig.json         # TypeScript config
└── package.json          # Dependencies
```

## Features

- Clean, minimal GCash-style login form
- Username & password fields
- Google OAuth button
- Blue gradient theme with sharp corners
- Responsive design
- Ready for JWT token handoff from FastAPI backend

## Next Steps

1. Set up FastAPI backend with OAuth2 and JWT
2. Wire frontend to `/login` and `/auth/google` endpoints
3. Store JWT tokens in local storage/cookies
4. Add dashboard/authenticated routes
