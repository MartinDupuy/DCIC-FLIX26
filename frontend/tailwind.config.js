/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        bg: '#141414',
        surface: '#1f1f1f',
        'surface-hover': '#2f2f2f',
        line: 'rgb(255 255 255 / 0.12)',
        fg: '#ffffff',
        'fg-muted': '#b3b3b3',
        'fg-subtle': '#8c8c8c',
        accent: '#e11d2a',
        'accent-hover': '#f2343f',
        'accent-fg': '#ff4d58',
        ok: '#46d369',
      },
      spacing: {
        gutter: 'clamp(1rem, 4vw, 3.5rem)',
      },
      boxShadow: {
        card: '0 14px 28px rgb(0 0 0 / 0.6)',
      },
      transitionTimingFunction: {
        suave: 'cubic-bezier(0.4, 0, 0.2, 1)',
      },
      keyframes: {
        'menu-in': {
          from: {
            opacity: '0',
            transform: 'translateY(-4px) scale(0.98)',
          },
          to: {
            opacity: '1',
            transform: 'none',
          },
        },
        'hero-progreso': {
          from: { transform: 'scaleX(0)' },
          to: { transform: 'scaleX(1)' },
        },
      },
      animation: {
        'menu-in': 'menu-in 150ms cubic-bezier(0.4, 0, 0.2, 1)',
        'hero-progreso': 'hero-progreso linear forwards',
      },
      borderRadius: {
        sm: '2px',
        md: '6px',
      },
    },
  },
  plugins: [],
}
