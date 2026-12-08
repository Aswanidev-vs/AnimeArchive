<template>
  <section class="home">
    <PageHeader
      kicker="Archive / Home"
      title="The archive"
      :description="`${stats.total} moments across ${stats.anime} series, kept by Haruki and Miyu`"
    >
      <template #actions>
        <NuxtLink to="/upload" class="btn btn--primary">
          <Upload :size="16" />
          Upload moments
        </NuxtLink>
      </template>
    </PageHeader>

    <div v-if="featured" class="feature">
      <div class="feature__frame">
        <img :src="featured.thumbUrl" :alt="featured.title || 'Featured moment'" class="feature__img" />
        <span class="feature__code">{{ catalogNo(featured.id) }}</span>
        <span class="feature__ep">{{ episodeNo(featured.episodeId) }}</span>
      </div>

      <div class="feature__card">
        <div class="feature__head">
          <span class="feature__kicker">Featured moment</span>
          <span class="feature__no">{{ catalogNo(featured.id) }}</span>
        </div>
        <h2 class="feature__title">{{ featured.title || 'Untitled' }}</h2>
        <p class="feature__series">
          {{ animeName(featured.animeId) }}
          <template v-if="featured.sceneTitle"> · {{ featured.sceneTitle }}</template>
        </p>

        <blockquote v-if="featured.notes" class="feature__notes">{{ featured.notes }}</blockquote>

        <dl class="feature__meta">
          <div class="feature__row">
            <dt>Added</dt>
            <dd>{{ shortDate(featured.uploadedAt) }}</dd>
          </div>
          <div class="feature__row">
            <dt>By</dt>
            <dd>{{ featured.uploadedBy === 'u1' ? 'Haruki' : 'Miyu' }}</dd>
          </div>
          <div v-if="dimensions(featured.width, featured.height)" class="feature__row">
            <dt>Size</dt>
            <dd>{{ dimensions(featured.width, featured.height) }}</dd>
          </div>
        </dl>

        <div v-if="featured.tags.length" class="feature__tags">
          <span v-for="t in featured.tags" :key="t" class="tag">{{ t }}</span>
        </div>

        <NuxtLink to="/gallery" class="btn feature__open">
          Open in gallery
          <ArrowUpRight :size="14" />
        </NuxtLink>
      </div>
    </div>

    <div class="counters" aria-label="Archive totals">
      <div v-for="s in statItems" :key="s.label" class="counter">
        <span class="counter__value">{{ String(s.value).padStart(3, '0') }}</span>
        <span class="counter__label">{{ s.label }}</span>
      </div>
    </div>

    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Recently added</h2>
        <NuxtLink to="/recent" class="section-link">View all <ArrowRight :size="12" /></NuxtLink>
      </div>
      <GalleryGrid :items="recent" mode="compact" :selected="new Set()" />
    </section>

    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Favourite series</h2>
        <NuxtLink to="/anime" class="section-link">Browse library <ArrowRight :size="12" /></NuxtLink>
      </div>
      <div class="series-grid">
        <AnimeCard v-for="a in favAnime" :key="a.id" :anime="a" />
      </div>
    </section>

    <section class="block">
      <div class="section-head">
        <h2 class="section-title">Recent collections</h2>
        <NuxtLink to="/collections" class="section-link">View all <ArrowRight :size="12" /></NuxtLink>
      </div>
      <div class="collection-grid">
        <CollectionCard v-for="c in recentCollections" :key="c.id" :collection="c" />
      </div>
    </section>

    <section class="add-strip">
      <div class="add-strip__copy">
        <h2 class="add-strip__title">Add frames to the archive</h2>
        <p class="add-strip__sub">JPEG, PNG or WebP. Metadata is indexed on upload.</p>
      </div>
      <NuxtLink to="/upload" class="btn btn--primary">Upload screenshots</NuxtLink>
    </section>
  </section>
</template>

<script setup lang="ts">
import { ref, onMounted, computed } from 'vue'
import { Upload, ArrowRight, ArrowUpRight } from '@lucide/vue'
import { api } from '~/services/api/client'
import type { Screenshot, Anime, Collection } from '~/services/api/types'
import { catalogNo, dimensions, episodeNo, shortDate } from '~/utils/catalog'

const recent = ref<Screenshot[]>([])
const favAnime = ref<Anime[]>([])
const allCollections = ref<Collection[]>([])
const allScreenshots = ref<Screenshot[]>([])
const allAnime = ref<Anime[]>([])

const featured = computed(() => allScreenshots.value[0])
const recentCollections = computed(() => allCollections.value.slice(0, 3))
const stats = computed(() => ({
  total: allScreenshots.value.length,
  anime: allAnime.value.length,
  collections: allCollections.value.length,
  favourites: allScreenshots.value.filter((s) => s.favourite).length,
}))
const statItems = computed(() => [
  { label: 'Frames', value: stats.value.total },
  { label: 'Series', value: stats.value.anime },
  { label: 'Collections', value: stats.value.collections },
  { label: 'Favourites', value: stats.value.favourites },
])

const animeName = (id: string) => allAnime.value.find((a) => a.id === id)?.title ?? ''

onMounted(async () => {
  const [shots, anime, cols] = await Promise.all([
    api.listScreenshots(),
    api.listAnime(),
    api.listCollections(),
  ])
  allScreenshots.value = shots
  allAnime.value = anime
  allCollections.value = cols
  recent.value = shots.slice(0, 6)
  favAnime.value = anime.filter((a) => a.favourite).slice(0, 4)
})
</script>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  gap: 32px;
}

/* Featured plate: image leads, index card beside it */
.feature {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(280px, 1fr);
  gap: 24px;
  align-items: start;
}
.feature__frame {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: var(--r-2);
  background: var(--elevated);
  aspect-ratio: 16 / 9;
}
.feature__img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.feature__code,
.feature__ep {
  position: absolute;
  top: 10px;
  padding: 2px 6px;
  border-radius: var(--r-1);
  background: rgba(20, 21, 17, 0.72);
  color: #ece7da;
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  letter-spacing: 0.04em;
  font-variant-numeric: tabular-nums;
}
.feature__code {
  left: 10px;
}
.feature__ep {
  left: 66px;
  color: rgba(236, 231, 218, 0.72);
}
.feature__card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  border: 1px solid var(--line);
  border-radius: var(--r-5);
  background: var(--surface);
}
.feature__head {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid var(--line);
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
}
.feature__kicker {
  color: var(--text-muted);
}
.feature__no {
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}
.feature__title {
  font-family: var(--font-display);
  font-size: 28px;
  line-height: 32px;
  font-weight: 500;
  letter-spacing: -0.01em;
}
.feature__series {
  font-family: var(--font-mono);
  font-size: 11px;
  line-height: 14px;
  color: var(--text-muted);
}
.feature__notes {
  padding: 6px 0 6px 12px;
  border-left: 2px solid var(--accent);
  font-family: var(--font-display);
  font-size: 14px;
  line-height: 20px;
  color: var(--text-2);
}
.feature__meta {
  display: flex;
  flex-direction: column;
  margin: 0;
  border-top: 1px solid var(--line);
}
.feature__row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 5px 0;
  border-bottom: 1px solid var(--line);
  font-size: 12px;
}
.feature__row dt {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
}
.feature__row dd {
  margin: 0;
  color: var(--text-2);
  font-variant-numeric: tabular-nums;
}
.feature__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
}
.feature__open {
  margin-top: 4px;
  align-self: flex-start;
}

/* Counters: one ruled row, not four cards */
.counters {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  border: 1px solid var(--line);
  border-radius: var(--r-5);
  background: var(--surface);
}
.counter {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 16px 20px;
}
.counter + .counter {
  border-left: 1px solid var(--line);
}
.counter__value {
  font-family: var(--font-mono);
  font-size: 26px;
  line-height: 30px;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
  letter-spacing: -0.02em;
}
.counter__label {
  font-family: var(--font-mono);
  font-size: 10px;
  line-height: 14px;
  color: var(--text-muted);
}

.block {
  display: flex;
  flex-direction: column;
}
.series-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 20px;
}
.collection-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 24px;
}

.add-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  flex-wrap: wrap;
  padding: 20px 24px;
  border: 1px solid var(--line);
  border-radius: var(--r-5);
  background: var(--surface);
}
.add-strip__title {
  font-family: var(--font-display);
  font-size: 20px;
  line-height: 26px;
  font-weight: 500;
}
.add-strip__sub {
  font-family: var(--font-mono);
  font-size: 11px;
  color: var(--text-muted);
  margin-top: 2px;
}

@media (max-width: 900px) {
  .feature {
    grid-template-columns: minmax(0, 1fr);
  }
  .feature__frame {
    min-height: 0;
    aspect-ratio: 16 / 10;
  }
}

@media (max-width: 767px) {
  .home {
    gap: 24px;
  }
  .counters {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  .counter:nth-child(3) {
    border-left: none;
  }
  .counter:nth-child(n + 3) {
    border-top: 1px solid var(--line);
  }
  .counter__value {
    font-size: 22px;
    line-height: 26px;
  }
  .feature__title {
    font-size: 24px;
    line-height: 28px;
  }
  .series-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px 12px;
  }
  .collection-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }
}
</style>
