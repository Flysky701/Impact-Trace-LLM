<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ content: string }>()

const staticTags = new Set((
  'a abbr address article aside b bdi bdo blockquote br caption cite code col colgroup dd del details dfn div dl dt em ' +
  'figcaption figure footer h1 h2 h3 h4 h5 h6 header hr i img ins kbd li main mark nav ol p pre q rp rt ruby s ' +
  'samp section small span strong style sub summary sup table tbody td tfoot th thead time tr u ul var wbr'
).split(' '))
const staticAttributes = new Set('class id style lang dir title alt width height colspan rowspan scope start value open datetime'.split(' '))
const inlineImage = /^data:image\/(?:png|jpe?g|gif|webp|avif);base64,[a-z0-9+/=\s]+$/i

const previewDocument = computed(() => {
  // A template keeps the input inert during parsing, before any bytes enter the iframe.
  const template = document.createElement('template')
  template.innerHTML = props.content
  for (const element of Array.from(template.content.querySelectorAll('*'))) {
    if (element.namespaceURI !== 'http://www.w3.org/1999/xhtml' || !staticTags.has(element.localName)) {
      element.remove()
      continue
    }
    for (const attribute of Array.from(element.attributes)) {
      const imageData = element.localName === 'img' && attribute.name === 'src' && inlineImage.test(attribute.value)
      if (!imageData && !staticAttributes.has(attribute.name)) element.removeAttributeNode(attribute)
    }
  }
  return `<!doctype html><html><head><meta charset="utf-8">
    <meta name="color-scheme" content="light dark">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'">
    </head><body>${template.innerHTML}</body></html>`
})
</script>

<template>
  <div class="file-preview">
    <p>静态预览。脚本、表单、链接和外部或相对资源已停用。</p>
    <iframe title="HTML 静态预览" sandbox="" referrerpolicy="no-referrer" :srcdoc="previewDocument" />
  </div>
</template>

<style scoped>
.file-preview { padding: 12px; }
.file-preview p { color: var(--muted); margin-bottom: 8px; }
.file-preview iframe { display: block; width: 100%; height: min(68vh, 750px); background: var(--surface); border: 1px solid var(--border); }
</style>
