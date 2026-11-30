<script setup lang="ts">
import MarkdownIt from 'markdown-it'
import { computed, useTemplateRef, watch } from 'vue'

const props = defineProps<{ content: string; fragment?: string }>()
const emit = defineEmits<{ follow: [destination: string] }>()
const preview = useTemplateRef<HTMLElement>('preview')

// Disable repository HTML and allow only safe absolute links or repository-relative destinations.
const markdown = new MarkdownIt({ html: false })
const externalLink = /^(https?:|mailto:)/i
markdown.validateLink = (url) => externalLink.test(url) || !/^(?:[a-z][a-z\d+.-]*:|\/\/|\\)/i.test(url)

markdown.renderer.rules.link_open = (tokens, index, options, _env, renderer) => {
  const token = tokens[index]
  const href = String(token.attrGet('href') ?? '')
  if (externalLink.test(href)) {
    token.attrSet('target', '_blank')
    token.attrSet('rel', 'noopener noreferrer')
  } else {
    token.attrSet('href', href.startsWith('#') ? `#readme-${href.slice(1)}` : '#')
    token.attrSet('data-repo-href', href)
  }
  return renderer.renderToken(tokens, index, options)
}

// Relative images cannot be served by the source endpoint. Keep their alternate text visible.
const renderImage = markdown.renderer.rules.image!
markdown.renderer.rules.image = (tokens, index, options, env, renderer) => {
  const token = tokens[index]
  return /^https?:\/\//i.test(String(token.attrGet('src') ?? ''))
    ? renderImage(tokens, index, options, env, renderer)
    : markdown.utils.escapeHtml(renderer.renderInlineAsText(token.children ?? [], options, env))
}

const rendered = computed(() => {
  const env = {}
  const tokens = markdown.parse(props.content, env)
  const headings = new Set<string>()
  for (let index = 0; index < tokens.length; index++) {
    if (tokens[index].type !== 'heading_open') continue
    const label = tokens[index + 1].children?.map(token => token.content).join('') ?? ''
    const slug = label.toLowerCase().replace(/[^\p{L}\p{N}\p{M}\s_-]/gu, '').replace(/\s/g, '-')
    let id = slug
    for (let occurrence = 1; headings.has(id); occurrence++) id = `${slug}-${occurrence}`
    headings.add(id)
    tokens[index].attrSet('id', `readme-${id}`)
  }
  return markdown.renderer.render(tokens, markdown.options, env)
})

function scrollToHeading(fragment: string) {
  try {
    const id = `readme-${decodeURIComponent(fragment)}`
    const heading = Array.from(preview.value?.querySelectorAll('[id]') ?? []).find(element => element.id === id)
    heading?.scrollIntoView?.()
  } catch {
    // Ignore malformed escape sequences in repository links.
  }
}

watch([preview, rendered, () => props.fragment], () => {
  if (props.fragment) scrollToHeading(props.fragment)
}, { flush: 'post' })

function followLink(event: MouseEvent) {
  if (!(event.target instanceof Element)) return
  const href = event.target.closest('a[data-repo-href]')?.getAttribute('data-repo-href')
  if (href == null) return
  event.preventDefault()
  if (href.startsWith('#')) scrollToHeading(href.slice(1))
  else if (href) emit('follow', href)
}
</script>

<template>
  <div ref="preview" class="readme-markdown" @click="followLink" v-html="rendered"></div>
</template>
