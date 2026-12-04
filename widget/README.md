# @saathi/widget

Dependency-free web component for AU Saathi. The source lives in
`backend/src/saathi/static/widget.js` (served at `/widget/v1/widget.js`); `npm pack` copies it here.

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
