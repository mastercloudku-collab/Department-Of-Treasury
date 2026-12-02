/** Tailwind scans Jinja templates and browser code for utility class names. */
module.exports = {
  content: ['./templates/**/*.html', './static/**/*.js'],
  theme: {
    extend: {
      colors: {
        sig: {
          green: '#155e50',
          ink: '#243b35',
          canvas: '#f7f9f8',
          lime: '#b7d964',
        },
      },
      fontFamily: {
        sans: ['DM Sans', 'system-ui', 'sans-serif'],
      },
    },
  },
  plugins: [],
};
