# @saathi/widget

Dependency-free web component for AU Saathi. The source lives in
`backend/src/saathi/static/widget.js`. After changing it, run `npm install` once and then `npm run build`
here: that writes the minified `widget.min.js` (about 11 KB gzipped) that the server sends at
`/widget/v1/widget.js`. A backend test fails if you forget. `npm pack` copies the minified build here.

```js
import "@saathi/widget";
```

```html
<saathi-chat api="https://assistant.example.com" api-key="pk_demo_123"></saathi-chat>
<saathi-chat api="https://assistant.example.com" api-key="pk_demo_123" mode="search-bar" lang="hinglish"></saathi-chat>
```

Attributes: `api`, `api-key`, `mode` (`chat` | `search-bar`), `lang` (`auto` | `en` | `hi` | `hinglish`),
`position` (`bottom-right` | `bottom-left`), `theme` and `accent` (hex colours). Branding can also be set
centrally through the admin config API (`brandColor`, `accentColor`, `title`, `greeting`).

For a search bar, reserve its height so the page does not jump when the script loads:

```css
saathi-chat[mode="search-bar"] { display: block; min-height: 50px; }
```

Brand and accent colours carry white text, so each must reach 4.5:1 contrast with white; a lighter colour
is ignored with a console warning. Accessibility and page-impact measurements:
`backend/eval/results/widget_quality.md`.
