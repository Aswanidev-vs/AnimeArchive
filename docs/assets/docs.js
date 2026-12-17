/* AnimeArchive developer manual interactions: theme, mobile nav, copy, tabs, TOC. */
(function () {
  'use strict'

  var root = document.documentElement
  var themeToggle = document.getElementById('theme-toggle')
  var copyStatus = document.getElementById('copy-status')

  /* ---------------------------------------------------------------- Theme */
  function applyTheme(theme, persist) {
    root.setAttribute('data-theme', theme)
    if (themeToggle) {
      var isLight = theme === 'light'
      themeToggle.setAttribute('aria-pressed', String(isLight))
      themeToggle.setAttribute('aria-label', isLight ? 'Switch to dark theme' : 'Switch to light theme')
    }
    var meta = document.querySelector('meta[name="theme-color"]')
    if (meta) meta.setAttribute('content', theme === 'light' ? '#e9ecf5' : '#07080c')
    if (persist) {
      try {
        localStorage.setItem('aa-theme', theme)
      } catch (error) {
        /* storage unavailable — theme still applies for this page view */
      }
    }
  }

  applyTheme(root.getAttribute('data-theme') === 'light' ? 'light' : 'dark', false)

  if (themeToggle) {
    themeToggle.addEventListener('click', function () {
      var next = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light'
      applyTheme(next, true)
    })
  }

  /* ----------------------------------------------------------- Mobile nav */
  var navToggle = document.getElementById('nav-toggle')
  var mobileNav = document.getElementById('mobile-nav')

  function setMobileNav(open) {
    if (!navToggle || !mobileNav) return
    mobileNav.hidden = !open
    navToggle.setAttribute('aria-expanded', String(open))
    navToggle.setAttribute('aria-label', open ? 'Close navigation' : 'Open navigation')
  }

  if (navToggle && mobileNav) {
    navToggle.addEventListener('click', function () {
      setMobileNav(mobileNav.hidden)
    })
    mobileNav.addEventListener('click', function (event) {
      if (event.target.closest('a')) setMobileNav(false)
    })
    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && !mobileNav.hidden) {
        setMobileNav(false)
        navToggle.focus()
      }
    })
    window.addEventListener('resize', function () {
      if (window.innerWidth > 900) setMobileNav(false)
    })
  }

  /* --------------------------------------------------------------- Copy */
  function announce(message) {
    if (!copyStatus) return
    copyStatus.textContent = ''
    window.setTimeout(function () {
      copyStatus.textContent = message
    }, 30)
  }

  function legacyCopy(text) {
    return new Promise(function (resolve, reject) {
      var area = document.createElement('textarea')
      area.value = text
      area.setAttribute('readonly', '')
      area.style.position = 'fixed'
      area.style.top = '-9999px'
      area.style.left = '-9999px'
      document.body.appendChild(area)
      area.select()
      var ok = false
      try {
        ok = document.execCommand('copy')
      } catch (error) {
        ok = false
      }
      area.remove()
      if (ok) resolve()
      else reject(new Error('Copy command failed'))
    })
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).catch(function () {
        return legacyCopy(text)
      })
    }
    return legacyCopy(text)
  }

  var copyTimers = new WeakMap()

  function setCopyFeedback(button, label, state) {
    var text = button.querySelector('.copy-btn__label')
    if (!button.dataset.originalLabel) {
      button.dataset.originalLabel = button.getAttribute('aria-label') || 'Copy code snippet'
    }
    if (state === 'copied') {
      button.classList.add('is-copied')
      if (text) text.textContent = 'Copied'
      button.setAttribute('aria-label', 'Copied to clipboard')
    } else {
      button.classList.remove('is-copied')
      if (text) text.textContent = 'Copy'
      button.setAttribute('aria-label', button.dataset.originalLabel)
    }
  }

  document.addEventListener('click', function (event) {
    var button = event.target.closest('.copy-btn')
    if (!button) return
    var snippet = button.closest('[data-snippet]')
    var code = snippet ? snippet.querySelector('pre code') : null
    if (!code) return

    var value = code.textContent || ''
    copyText(value)
      .then(function () {
        setCopyFeedback(button, 'Copy', 'copied')
        announce('Copied code snippet to clipboard.')
        var existing = copyTimers.get(button)
        if (existing) window.clearTimeout(existing)
        copyTimers.set(
          button,
          window.setTimeout(function () {
            setCopyFeedback(button, 'Copy', 'reset')
          }, 2000),
        )
      })
      .catch(function () {
        setCopyFeedback(button, 'Copy', 'reset')
        announce('Could not copy automatically. Select the code and copy it manually.')
      })
  })

  /* --------------------------------------------------------------- Tabs */
  function activateTab(group, targetTab) {
    var tabs = Array.prototype.slice.call(group.querySelectorAll('[role="tab"]'))
    tabs.forEach(function (tab) {
      var selected = tab === targetTab
      tab.setAttribute('aria-selected', String(selected))
      tab.setAttribute('tabindex', selected ? '0' : '-1')
      var panelId = tab.getAttribute('aria-controls')
      var panel = panelId ? document.getElementById(panelId) : null
      if (panel) panel.hidden = !selected
    })
  }

  Array.prototype.forEach.call(document.querySelectorAll('[data-tabs]'), function (group) {
    var tabs = Array.prototype.slice.call(group.querySelectorAll('[role="tab"]'))
    tabs.forEach(function (tab, index) {
      tab.addEventListener('click', function () {
        activateTab(group, tab)
      })
      tab.addEventListener('keydown', function (event) {
        var nextIndex = null
        if (event.key === 'ArrowRight') nextIndex = (index + 1) % tabs.length
        else if (event.key === 'ArrowLeft') nextIndex = (index - 1 + tabs.length) % tabs.length
        else if (event.key === 'Home') nextIndex = 0
        else if (event.key === 'End') nextIndex = tabs.length - 1
        if (nextIndex === null) return
        event.preventDefault()
        var nextTab = tabs[nextIndex]
        activateTab(group, nextTab)
        nextTab.focus()
      })
    })
  })

  /* --------------------------------------------------- TOC scroll spy */
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll('.toc__link'))
  var sections = tocLinks
    .map(function (link) {
      var id = (link.getAttribute('href') || '').replace('#', '')
      var el = id ? document.getElementById(id) : null
      return el ? { id: id, el: el, link: link } : null
    })
    .filter(Boolean)

  if (sections.length) {
    var ticking = false

    function updateToc() {
      ticking = false
      var line = 150
      var active = sections[0]
      for (var i = 0; i < sections.length; i += 1) {
        var top = sections[i].el.getBoundingClientRect().top
        if (top <= line) active = sections[i]
      }
      sections.forEach(function (item) {
        var on = item === active
        item.link.classList.toggle('is-active', on)
        if (on) item.link.setAttribute('aria-current', 'location')
        else item.link.removeAttribute('aria-current')
      })
    }

    function requestTocUpdate() {
      if (ticking) return
      ticking = true
      window.requestAnimationFrame(updateToc)
    }

    window.addEventListener('scroll', requestTocUpdate, { passive: true })
    window.addEventListener('resize', requestTocUpdate)
    updateToc()
  }
})()
