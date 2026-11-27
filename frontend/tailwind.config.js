/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: { sans: ['Inter', 'system-ui', 'sans-serif'] },
      colors: {
        brand: { 50: '#EFF6FF', 100: '#DBEAFE', 200: '#BFDBFE', 500: '#2F7BE5', 600: '#1F66CC', 700: '#1B54A8' },
        teal: { 50: '#F0FDFA', 100: '#CCFBF1', 500: '#14B8A6', 600: '#0D9488', 700: '#0F766E' },
        ink: { 900: '#1E293B', 700: '#334155', 500: '#64748B', 400: '#94A3B8' },
        line: '#E5EAF0', mist: '#F7FAFC',
      },
      borderRadius: { xl: '0.9rem' },
    },
  },
  plugins: [],
}
