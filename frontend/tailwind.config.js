/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Inverted scale: high number = darker surface, low number = lighter text.
        navy: {
          950: '#090b10',
          900: '#0d1117',
          800: '#161b22',
          700: '#1b212b',
          600: '#272f3b',
          500: '#3a4452',
          400: '#768294',
          300: '#a9b4c2',
          200: '#cdd6e0',
          100: '#e6edf3',
        },
        accent: {
          DEFAULT: '#6ea8ff',
          hover: '#8cbcff',
          dim: '#1b2c47',
          soft: '#22304a',
          ring: 'rgba(110,168,255,0.35)',
        },
      },
      fontFamily: {
        sans: ['Inter', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
        mono: ['ui-monospace', 'SFMono-Regular', 'Menlo', 'monospace'],
      },
      borderRadius: {
        xl2: '1rem',
      },
      boxShadow: {
        card: '0 1px 2px rgba(0,0,0,0.3), 0 4px 16px rgba(0,0,0,0.25)',
        raised: '0 8px 32px rgba(0,0,0,0.45)',
        glow: '0 0 0 1px rgba(110,168,255,0.25), 0 8px 24px rgba(110,168,255,0.12)',
      },
      keyframes: {
        'fade-in': {
          '0%': { opacity: '0', transform: 'translateY(4px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'slide-up': {
          '0%': { opacity: '0', transform: 'translateY(12px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        shimmer: {
          '100%': { transform: 'translateX(100%)' },
        },
      },
      animation: {
        'fade-in': 'fade-in 0.25s ease-out',
        'slide-up': 'slide-up 0.3s cubic-bezier(0.16,1,0.3,1)',
        shimmer: 'shimmer 1.6s infinite',
      },
    },
  },
  plugins: [],
}
