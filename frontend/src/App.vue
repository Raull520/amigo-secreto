<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'

// --- Participantes -------------------------------------------------------- //
const participants = ref([])
// Líder del intercambio: si se marca, recibe una copia del mapeo (plan B).
const leaderId = ref('')
const form = ref({ name: '', email: '', intro: '', descriptor: '' })

// --- Reglas --------------------------------------------------------------- //
const blacklist = ref([])
const whitelist = ref([])
const blacklistGiver = ref('')
const blacklistReceiver = ref('')
const whitelistGiver = ref('')
const whitelistReceiver = ref('')

// --- SMTP / correo -------------------------------------------------------- //
const emailConfig = ref({
  host: 'smtp.gmail.com',
  port: 587,
  username: '',
  password: '',
  fromName: 'Amigo Secreto',
})
const showEmailPassword = ref(false)
const drawing = ref(false)
const sending = ref(false)
const rollingName = ref('')
const avatarPool = ref([])
const assignments = ref([])
const runMode = ref('draw')
const sendResults = ref(null)
const sendLeaderCopy = ref(false)
const copiedMapping = ref(false)
const resultPanel = ref(null)
const errorMessage = ref('')
const noticeMessage = ref('')

// --- Estado de la conexión con el backend --------------------------------- //
const backendOnline = ref(null)

async function checkBackend() {
  try {
    const res = await fetch('/api/health', { cache: 'no-store' })
    backendOnline.value = res.ok
  } catch {
    backendOnline.value = false
  }
  return backendOnline.value
}

onMounted(checkBackend)

// POST con un reintento, para no fallar por un reload momentáneo del backend.
async function postJson(path, payload) {
  let lastError
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const res = await fetch(path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      backendOnline.value = true
      return { data: await res.json(), response: res }
    } catch (err) {
      lastError = err
      backendOnline.value = false
      if (attempt === 0) await new Promise((resolve) => setTimeout(resolve, 900))
    }
  }
  throw lastError
}

const names = computed(() => participants.value.map((p) => p.name))
const leader = computed(
  () => participants.value.find((p) => p.id === leaderId.value) || null,
)
const canDraw = computed(
  () => participants.value.length >= 2 && !drawing.value && !sending.value,
)
const canSend = computed(() => assignments.value.length > 0 && !drawing.value && !sending.value)

// --- Líder del intercambio (plan B) --------------------------------------- //
function setLeader(id) {
  if (leaderId.value === id) {
    leaderId.value = ''
    return
  }
  leaderId.value = id
  // Marcar al líder activa la copia; se puede destildar en el momento de enviar.
  sendLeaderCopy.value = true
}

function buildMappingText() {
  const lines = assignments.value.map((a) => `• ${a.giver} → ${a.receiver}`)
  return ['📋 Copia del organizador — Amigo secreto 🎄', ...lines].join('\n')
}

async function copyMapping() {
  try {
    await navigator.clipboard.writeText(buildMappingText())
    copiedMapping.value = true
    setTimeout(() => (copiedMapping.value = false), 1500)
  } catch {
    errorMessage.value = 'No se pudo copiar el mapeo al portapapeles.'
  }
}

// --- Participantes -------------------------------------------------------- //
function addParticipant() {
  const name = form.value.name.trim()
  const email = form.value.email.trim()
  if (!name) {
    errorMessage.value = 'El Nombre es obligatorio.'
    return
  }
  if (!email) {
    errorMessage.value = 'El email es obligatorio: es el único canal de envío.'
    return
  }
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    errorMessage.value = 'El email no parece válido (ej. juan@correo.com).'
    return
  }
  if (names.value.includes(name)) {
    errorMessage.value = `Ya existe un participante llamado "${name}".`
    return
  }
  participants.value.push({
    id: crypto.randomUUID(),
    name,
    email,
    intro: form.value.intro.trim(),
    descriptor: form.value.descriptor.trim(),
  })
  form.value = { name: '', email: '', intro: '', descriptor: '' }
  errorMessage.value = ''
}

function removeParticipant(id) {
  const target = participants.value.find((p) => p.id === id)
  participants.value = participants.value.filter((p) => p.id !== id)
  if (!target) return
  if (leaderId.value === id) leaderId.value = ''
  blacklist.value = blacklist.value.filter(
    (r) => r.giver !== target.name && r.receiver !== target.name,
  )
  whitelist.value = whitelist.value.filter(
    (r) => r.giver !== target.name && r.receiver !== target.name,
  )
}

// --- Reglas --------------------------------------------------------------- //
function addRule(type) {
  const isBlacklist = type === 'blacklist'
  const giver = (isBlacklist ? blacklistGiver : whitelistGiver).value
  const receiver = (isBlacklist ? blacklistReceiver : whitelistReceiver).value
  if (!giver || !receiver) {
    errorMessage.value = 'Elegí quién regala y a quién.'
    return
  }
  if (giver === receiver) {
    errorMessage.value = 'Nadie puede regalarse a sí mismo.'
    return
  }
  const store = isBlacklist ? blacklist : whitelist
  const exists = store.value.some((r) => r.giver === giver && r.receiver === receiver)
  if (exists) {
    errorMessage.value = 'Esa regla ya existe.'
    return
  }
  store.value.push({ id: crypto.randomUUID(), giver, receiver })
  if (isBlacklist) {
    blacklistReceiver.value = ''
  } else {
    whitelistReceiver.value = ''
  }
  errorMessage.value = ''
}

function removeRule(type, id) {
  if (type === 'blacklist') {
    blacklist.value = blacklist.value.filter((r) => r.id !== id)
  } else {
    whitelist.value = whitelist.value.filter((r) => r.id !== id)
  }
}

// --- Sorteo --------------------------------------------------------------- //
async function runDraw(withSuspense) {
  errorMessage.value = ''
  noticeMessage.value = ''
  sendResults.value = null
  assignments.value = []

  if (participants.value.length < 2) {
    errorMessage.value = 'Agregá al menos 2 participantes.'
    return
  }
  if (new Set(names.value).size !== names.value.length) {
    errorMessage.value = 'Los nombres deben ser únicos.'
    return
  }

  runMode.value = withSuspense ? 'draw' : 'simulate'
  drawing.value = true
  rollingName.value = ''
  avatarPool.value = withSuspense ? [...names.value] : []

  const rollInterval = withSuspense
    ? setInterval(() => {
        const pool = names.value
        if (!pool.length) return
        rollingName.value = pool[Math.floor(Math.random() * pool.length)]
        avatarPool.value = [...pool].sort(() => Math.random() - 0.5)
      }, 90)
    : null

  try {
    const [result] = await Promise.all([
      postJson('/api/draw', {
        participants: participants.value.map((p) => ({
          name: p.name,
          email: p.email,
          intro: p.intro,
          descriptor: p.descriptor,
        })),
        blacklist: blacklist.value.map((r) => ({ giver: r.giver, receiver: r.receiver })),
        whitelist: whitelist.value.map((r) => ({ giver: r.giver, receiver: r.receiver })),
      }),
      // El sorteo real tiene suspenso (3 a 4.5s); el simulacro es instantáneo.
      withSuspense
        ? new Promise((resolve) => setTimeout(resolve, 3000 + Math.random() * 1500))
        : Promise.resolve(),
    ])
    const { data, response } = result

    if (!response.ok) {
      errorMessage.value = data.detail || 'No se pudo generar el sorteo.'
      return
    }
    assignments.value = data.assignments
    noticeMessage.value = withSuspense
      ? '¡Sorteo generado! Se formó una única cadena cerrada válida.'
      : 'Simulación lista: esto es lo que le tocaría a cada uno. No se envió nada.'

    // Llevamos la vista al mapeo: antes quedaba abajo del todo y parecía vacío.
    await nextTick()
    resultPanel.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  } catch {
    backendOnline.value = false
    errorMessage.value =
      "El backend no responde. Fijate que esté abierta la ventana 'Gift Exchange - Backend' (o volvé a correr start.bat)."
  } finally {
    if (rollInterval) clearInterval(rollInterval)
    rollingName.value = ''
    avatarPool.value = []
    drawing.value = false
  }
}

function generateDraw() {
  return runDraw(true)
}

function simulateDraw() {
  return runDraw(false)
}

// --- Envío por email ------------------------------------------------------ //
function leaderGuard() {
  if (!sendLeaderCopy.value) return null
  if (!leader.value) {
    return (
      'Marcá al líder (⭐) para mandarle la copia, o destildá ' +
      '"Enviar copia al líder (plan B)".'
    )
  }
  if (!leader.value.email) {
    return `El líder (${leader.value.name}) no tiene email cargado.`
  }
  return null
}

function normalizeResults(data) {
  return {
    sent: data.sent,
    failed: data.failed,
    rows: (data.results || []).map((r) => ({
      name: r.label,
      target: r.email,
      kind: r.kind || 'assignment',
      ok: r.ok,
      detail: r.detail,
    })),
  }
}

async function sendAssignments() {
  errorMessage.value = ''
  noticeMessage.value = ''
  sendResults.value = null

  const config = emailConfig.value
  if (!config.host.trim() || !config.username.trim() || !config.password) {
    errorMessage.value =
      'Completá host, casilla y contraseña de aplicación antes de enviar.'
    return
  }
  const withoutEmail = assignments.value.filter((a) => !a.email)
  if (withoutEmail.length) {
    errorMessage.value = `Sin email: ${withoutEmail.map((a) => a.giver).join(', ')}.`
    return
  }
  const leaderError = leaderGuard()
  if (leaderError) {
    errorMessage.value = leaderError
    return
  }

  const payload = {
    account: {
      host: config.host.trim(),
      port: Number(config.port) || 587,
      username: config.username.trim(),
      password: config.password,
      from_name: config.fromName.trim() || 'Amigo Secreto',
    },
    messages: assignments.value.map((a) => ({
      label: a.giver,
      email: a.email,
      subject: '🎄 Tu amigo secreto',
      body: a.message,
    })),
  }
  if (sendLeaderCopy.value) {
    // El plan B va en un correo APARTE, con su propio asunto.
    payload.backup_message = {
      label: `Plan B — ${leader.value.name}`,
      email: leader.value.email,
      subject: '📋 Mapeo completo (plan B) — Amigo secreto',
      body: buildMappingText(),
    }
  }

  sending.value = true
  try {
    const { data, response } = await postJson('/api/send-email', payload)
    if (!response.ok) {
      errorMessage.value = data.detail || 'No se pudieron enviar los correos.'
      return
    }
    sendResults.value = normalizeResults(data)
    noticeMessage.value =
      `Enviados ${data.sent} correo(s). Fallidos: ${data.failed}.` +
      (payload.backup_message
        ? ` Incluye la copia aparte para ${leader.value.name}.`
        : '')
  } catch {
    backendOnline.value = false
    errorMessage.value =
      "El backend no responde para enviar. ¿Sigue abierta la ventana 'Gift Exchange - Backend'?"
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <div class="fondo-navideno min-h-screen text-slate-800">
    <div class="mx-auto max-w-5xl px-4 py-10">
      <!-- Encabezado -->
      <header class="mb-10 text-center">
        <p class="mb-3 text-5xl">🎁</p>
        <h1
          class="bg-gradient-to-r from-emerald-600 via-emerald-500 to-red-500 bg-clip-text text-4xl font-black tracking-tight text-transparent md:text-5xl"
        >
          Gift Exchange
        </h1>
        <p class="mt-3 text-slate-600">
          Amigo secreto con ciclo cerrado, blacklist y whitelist — y mensajes personalizados por email.
        </p>
        <div class="mt-3 flex items-center justify-center gap-2 text-xs">
          <span
            class="h-2 w-2 rounded-full"
            :class="{
              'bg-emerald-500': backendOnline === true,
              'bg-rose-500': backendOnline === false,
              'bg-slate-500': backendOnline === null,
            }"
          ></span>
          <span class="text-slate-600">
            {{
              backendOnline === false
                ? 'Backend desconectado — corré start.bat'
                : backendOnline === true
                  ? 'Backend conectado'
                  : 'Verificando backend…'
            }}
          </span>
        </div>
      </header>

      <!-- Alertas -->
      <div
        v-if="errorMessage"
        class="mb-6 rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-rose-800"
      >
        ⚠️ {{ errorMessage }}
      </div>
      <div
        v-if="noticeMessage"
        class="mb-6 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-emerald-800"
      >
        ✅ {{ noticeMessage }}
      </div>

      <div class="grid gap-8 lg:grid-cols-2">
        <!-- 1. Participantes -->
        <section class="rounded-2xl border border-emerald-100 bg-white/80 p-6 shadow-xl backdrop-blur">
          <h2 class="mb-4 text-lg font-bold">1 · Participantes</h2>

          <div class="mb-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
            <label class="block">
              <span class="mb-1 block text-xs text-slate-600">Nombre *</span>
              <input
                v-model="form.name"
                placeholder="Juan"
                class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
              />
            </label>
            <label class="block">
              <span class="mb-1 block text-xs text-slate-600">Email *</span>
              <input
                v-model="form.email"
                placeholder="juan@correo.com"
                class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
              />
            </label>
            <p class="text-xs text-slate-600 sm:col-span-2">
              El email es el canal de envío: acá le va a llegar a quién le toca regalar.
            </p>
            <label class="block sm:col-span-2">
              <span class="mb-1 block text-xs text-slate-600">Inicio de mensaje — quien regala</span>
              <input
                v-model="form.intro"
                placeholder="Ej: ¡Hola Juan! Te tocó regalarle a:"
                class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
              />
            </label>
            <label class="block sm:col-span-2">
              <span class="mb-1 block text-xs text-slate-600">
                Mensaje para quien le regala — quien recibe
              </span>
              <input
                v-model="form.descriptor"
                placeholder="Ej: Pedro"
                class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
              />
            </label>
          </div>

          <button
            class="w-full rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-emerald-400"
            @click="addParticipant"
          >
            Agregar
          </button>

          <p class="mt-3 text-xs text-slate-600">
            El mensaje final se arma así:
            <span class="text-emerald-700">Inicio del que regala</span> +
            <span class="text-red-600">mensaje de quien recibe</span>.
          </p>
          <p class="mt-1 text-xs text-slate-600">
            Con
            <span class="text-amber-700">⭐</span>
            marcás al líder del intercambio: es quien puede recibir la copia completa del
            sorteo (plan B).
          </p>

          <TransitionGroup name="list" tag="ul" class="mt-4 space-y-2">
            <li
              v-for="p in participants"
              :key="p.id"
              class="flex items-start gap-3 rounded-lg bg-emerald-50 px-3 py-2"
            >
              <span
                class="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-emerald-400 to-emerald-600 text-sm font-bold text-slate-950"
              >
                {{ p.name.charAt(0).toUpperCase() }}
              </span>
              <div class="min-w-0 flex-1">
                <div class="truncate font-medium">
                  {{ p.name }}
                  <span
                    v-if="leaderId === p.id"
                    class="ml-1 rounded-full bg-amber-400/20 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700"
                  >
                    ⭐ Líder
                  </span>
                </div>
                <div class="truncate text-xs text-slate-600">✉️ {{ p.email }}</div>
                <div v-if="p.intro" class="truncate text-xs text-emerald-700/80">
                  Inicio: “{{ p.intro }}”
                </div>
                <div v-if="p.descriptor" class="truncate text-xs text-red-600/80">
                  Etiqueta: “{{ p.descriptor }}”
                </div>
              </div>
              <div class="flex shrink-0 items-center gap-1">
                <button
                  class="rounded-md px-2 py-1 text-sm transition"
                  :class="
                    leaderId === p.id
                      ? 'bg-amber-400/20 text-amber-700'
                      : 'text-slate-600 hover:text-amber-700'
                  "
                  :title="
                    leaderId === p.id
                      ? 'Quitar como líder'
                      : 'Marcar como líder (recibe la copia del mapeo)'
                  "
                  @click="setLeader(p.id)"
                >
                  ⭐
                </button>
                <button
                  class="text-slate-600 transition hover:text-rose-600"
                  @click="removeParticipant(p.id)"
                >
                  ✕
                </button>
              </div>
            </li>
          </TransitionGroup>
          <p v-if="!participants.length" class="mt-4 text-sm text-slate-600">
            Todavía no agregaste participantes.
          </p>
        </section>

        <!-- 2. Reglas -->
        <section class="rounded-2xl border border-emerald-100 bg-white/80 p-6 shadow-xl backdrop-blur">
          <h2 class="mb-4 text-lg font-bold">2 · Reglas</h2>

          <h3 class="mb-2 text-sm font-semibold text-rose-700">🚫 Blacklist (no puede regalarle a)</h3>
          <div class="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <select
              v-model="blacklistGiver"
              class="rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none focus:border-rose-400"
            >
              <option value="">Regala…</option>
              <option v-for="n in names" :key="`bl-g-${n}`" :value="n">{{ n }}</option>
            </select>
            <select
              v-model="blacklistReceiver"
              class="rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none focus:border-rose-400"
            >
              <option value="">…no a</option>
              <option v-for="n in names" :key="`bl-r-${n}`" :value="n">{{ n }}</option>
            </select>
            <button
              class="rounded-lg border border-rose-500/50 px-3 py-2 text-sm font-semibold text-rose-800 transition hover:bg-rose-500/20"
              @click="addRule('blacklist')"
            >
              Añadir
            </button>
          </div>
          <TransitionGroup name="list" tag="ul" class="mb-2 space-y-1">
            <li
              v-for="r in blacklist"
              :key="r.id"
              class="flex items-center gap-2 rounded-md bg-rose-500/10 px-3 py-1.5 text-sm"
            >
              <span class="truncate">{{ r.giver }} <span class="text-slate-600">✗</span> {{ r.receiver }}</span>
              <button class="ml-auto text-slate-600 hover:text-rose-600" @click="removeRule('blacklist', r.id)">
                ✕
              </button>
            </li>
          </TransitionGroup>

          <h3 class="mb-2 mt-6 text-sm font-semibold text-emerald-700">✅ Whitelist (debe regalarle a)</h3>
          <div class="mb-3 grid grid-cols-1 gap-2 sm:grid-cols-[1fr_1fr_auto]">
            <select
              v-model="whitelistGiver"
              class="rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-400"
            >
              <option value="">Regala…</option>
              <option v-for="n in names" :key="`wl-g-${n}`" :value="n">{{ n }}</option>
            </select>
            <select
              v-model="whitelistReceiver"
              class="rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none focus:border-emerald-400"
            >
              <option value="">…obligado a</option>
              <option v-for="n in names" :key="`wl-r-${n}`" :value="n">{{ n }}</option>
            </select>
            <button
              class="rounded-lg border border-emerald-500/50 px-3 py-2 text-sm font-semibold text-emerald-800 transition hover:bg-emerald-500/20"
              @click="addRule('whitelist')"
            >
              Añadir
            </button>
          </div>
          <TransitionGroup name="list" tag="ul" class="space-y-1">
            <li
              v-for="r in whitelist"
              :key="r.id"
              class="flex items-center gap-2 rounded-md bg-emerald-500/10 px-3 py-1.5 text-sm"
            >
              <span class="truncate">{{ r.giver }} <span class="text-slate-600">→</span> {{ r.receiver }}</span>
              <button class="ml-auto text-slate-600 hover:text-emerald-700" @click="removeRule('whitelist', r.id)">
                ✕
              </button>
            </li>
          </TransitionGroup>
        </section>
      </div>

      <!-- 3. Envío por email -->
      <section class="mt-8 rounded-2xl border border-emerald-100 bg-white/80 p-6 shadow-xl backdrop-blur">
        <h2 class="mb-4 text-lg font-bold">3 · Envío por email</h2>

        <div class="grid gap-3 sm:grid-cols-3">
          <label class="block sm:col-span-2">
            <span class="mb-1 block text-xs text-slate-600">Servidor SMTP</span>
            <input
              v-model="emailConfig.host"
              placeholder="smtp.gmail.com"
              class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
            />
          </label>
          <label class="block">
            <span class="mb-1 block text-xs text-slate-600">Puerto</span>
            <input
              v-model="emailConfig.port"
              placeholder="587"
              class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
            />
          </label>
          <label class="block sm:col-span-2">
            <span class="mb-1 block text-xs text-slate-600">Casilla desde la que se envía</span>
            <input
              v-model="emailConfig.username"
              placeholder="tu-correo@gmail.com"
              class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
            />
          </label>
          <label class="block">
            <span class="mb-1 block text-xs text-slate-600">Nombre del remitente</span>
            <input
              v-model="emailConfig.fromName"
              placeholder="Amigo Secreto"
              class="w-full rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
            />
          </label>
          <label class="block sm:col-span-3">
            <span class="mb-1 block text-xs text-slate-600">Contraseña de aplicación</span>
            <div class="flex gap-2">
              <input
                v-model="emailConfig.password"
                :type="showEmailPassword ? 'text' : 'password'"
                placeholder="xxxx xxxx xxxx xxxx"
                class="flex-1 rounded-lg border border-emerald-200 bg-white px-3 py-2 text-sm outline-none transition focus:border-emerald-400"
              />
              <button
                class="rounded-lg border border-emerald-200 px-4 py-2 text-sm transition hover:border-emerald-400"
                @click="showEmailPassword = !showEmailPassword"
              >
                {{ showEmailPassword ? 'Ocultar' : 'Mostrar' }}
              </button>
            </div>
          </label>
        </div>
        <p class="mt-3 text-xs text-slate-600">
          Gmail: <span class="text-emerald-700">smtp.gmail.com</span> puerto
          <span class="text-emerald-700">587</span> y una
          <span class="text-emerald-700">contraseña de aplicación</span> (no tu clave normal).
          La contraseña no se guarda: solo se usa para enviar en el momento.
        </p>
      </section>

      <!-- 4. Sorteo -->
      <section class="mt-10 text-center">
        <div class="flex flex-wrap items-center justify-center gap-3">
          <button
            :disabled="!canDraw"
            class="rounded-2xl bg-gradient-to-r from-emerald-400 to-emerald-500 px-10 py-4 text-lg font-black text-slate-950 shadow-lg shadow-emerald-500/20 transition hover:scale-[1.03] disabled:cursor-not-allowed disabled:opacity-40"
            @click="generateDraw"
          >
            <span v-if="!drawing">🎲 Generar Sorteo</span>
            <span v-else>✨ Barajando…</span>
          </button>

          <button
            :disabled="!canDraw"
            class="rounded-2xl border border-red-400/60 bg-red-500/10 px-6 py-4 text-base font-bold text-red-700 transition hover:bg-red-500/20 disabled:cursor-not-allowed disabled:opacity-40"
            @click="simulateDraw"
          >
            🧪 Simulacro
          </button>
        </div>
        <p class="mt-3 text-xs text-slate-600">
          El <span class="text-red-700">simulacro</span> arma el sorteo y te muestra el
          <span class="text-amber-700">mapeo completo</span> (quién le regala a quién), pero
          <span class="text-emerald-700">no envía nada</span> ni necesita la configuración de
          correo. El <span class="text-emerald-700">sorteo real</span>, en cambio, no muestra el
          mapeo: los mensajes salen directo al enviar.
        </p>

        <div
          v-if="drawing"
          class="mx-auto mt-8 max-w-xl rounded-2xl border border-emerald-100 bg-white/80 p-6"
        >
          <div class="grid grid-cols-4 gap-3 sm:grid-cols-6">
            <span
              v-for="(avatar, i) in avatarPool"
              :key="`${avatar}-${i}`"
              class="animate-shuffle grid h-12 w-12 place-items-center rounded-full bg-gradient-to-br from-emerald-400 to-emerald-600 font-bold text-slate-950"
              :style="{ animationDelay: `${i * 0.08}s` }"
            >
              {{ avatar.charAt(0).toUpperCase() }}
            </span>
          </div>
          <p class="mt-6 font-mono text-2xl text-emerald-700">{{ rollingName || '…' }}</p>
          <p class="mt-2 text-sm text-slate-600">Buscando una cadena cerrada válida…</p>
        </div>

        <Transition name="pop">
          <div
            v-if="assignments.length && !drawing"
            ref="resultPanel"
            class="mx-auto mt-8 max-w-2xl scroll-mt-6"
          >
            <h3 class="mb-1 text-xl font-bold">
              {{ runMode === 'simulate' ? '🧪 Simulación (sin enviar)' : '🎉 Cadena cerrada generada' }}
            </h3>
            <p class="mb-4 text-sm text-slate-600">
              {{
                runMode === 'simulate'
                  ? 'Así quedaría el sorteo y esto es lo que recibiría cada persona.'
                  : 'El sorteo quedó cerrado. Los mensajes salen directo al enviar, sin pasar por la pantalla.'
              }}
            </p>

            <!-- Vista previa: SOLO en el simulacro. En el sorteo real no se muestra,
                 porque ver el mapeo (o el mensaje, que nombra al receptor) arruina
                 la sorpresa. -->
            <template v-if="runMode === 'simulate'">
              <!-- Mapeo completo: quién le regala a quién, de un vistazo -->
              <div
                class="mb-5 rounded-xl border border-amber-400/30 bg-amber-400/5 px-4 py-3 text-left"
              >
                <div class="mb-2 flex items-center justify-between gap-2">
                  <h4 class="text-sm font-bold text-amber-700">
                    🧭 Mapeo completo — quién le regala a quién
                  </h4>
                  <button
                    class="shrink-0 rounded-md border border-amber-400/40 px-3 py-1 text-xs text-amber-700 transition hover:bg-amber-400/10"
                    @click="copyMapping"
                  >
                    {{ copiedMapping ? '¡Copiado!' : 'Copiar' }}
                  </button>
                </div>
                <ul class="grid gap-1 text-sm sm:grid-cols-2">
                  <li v-for="a in assignments" :key="`map-${a.giver}`">
                    <span class="font-semibold text-emerald-700">{{ a.giver }}</span>
                    <span class="text-slate-600"> → </span>
                    <span class="font-semibold text-red-600">{{ a.receiver }}</span>
                  </li>
                </ul>
                <p v-if="leader" class="mt-2 text-xs text-amber-700/80">
                  Al enviar, {{ leader.name }} recibe esta copia como plan B,
                  en un correo aparte del sorteo.
                </p>
                <p v-else class="mt-2 text-xs text-slate-600">
                  Marcá al líder con ⭐ para que reciba esta copia como plan B.
                </p>
              </div>

              <ul class="grid gap-3 text-left sm:grid-cols-2">
                <li
                  v-for="a in assignments"
                  :key="a.giver"
                  class="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3"
                >
                  <div class="text-sm">
                    <span class="font-semibold text-emerald-700">{{ a.giver }}</span>
                    <span class="text-slate-600"> le regala a </span>
                    <span class="font-semibold text-red-600">{{ a.receiver }}</span>
                  </div>
                  <p class="mt-2 text-xs text-slate-600">💬 Mensaje que recibe {{ a.giver }}:</p>
                  <p class="text-sm text-slate-700">“{{ a.message }}”</p>
                </li>
              </ul>
            </template>

            <!-- Sorteo real: sin vista previa -->
            <div
              v-else
              class="mb-5 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-left"
            >
              <p class="text-sm text-slate-700">
                🔒 <span class="font-semibold">Sin vista previa.</span>
                Es un sorteo real: acá no se muestra quién le regala a quién, así la sorpresa
                queda intacta — tampoco para vos.
              </p>
              <p class="mt-2 text-xs text-slate-600">
                Si querés conservar el mapeo como respaldo, tildá
                <span class="text-amber-700">“Enviar copia al líder (plan B)”</span>
                acá abajo: te llega por correo, aparte del sorteo.
              </p>
            </div>

            <label
              class="mt-6 flex items-center justify-center gap-2 text-sm text-emerald-700"
            >
              <input
                v-model="sendLeaderCopy"
                type="checkbox"
                class="h-4 w-4 accent-amber-400"
              />
              <span>⭐ Enviar copia al líder (plan B)</span>
              <span v-if="leader" class="text-slate-600">— {{ leader.name }}</span>
            </label>
            <p
              v-if="sendLeaderCopy && leader"
              class="mt-1 text-xs text-slate-600"
            >
              Si {{ leader.name }} también participa del sorteo, recibe
              <span class="text-amber-700">dos correos separados</span>: el suyo y la copia.
            </p>

            <button
              :disabled="!canSend"
              class="mt-4 rounded-2xl bg-gradient-to-r from-red-500 to-red-600 px-8 py-3 text-base font-bold text-white shadow-lg shadow-red-500/20 transition hover:scale-[1.03] disabled:cursor-not-allowed disabled:opacity-40"
              @click="sendAssignments"
            >
              <span v-if="sending">Enviando…</span>
              <span v-else>✉️ Enviar por email</span>
            </button>
          </div>
        </Transition>

        <div
          v-if="sendResults"
          class="mx-auto mt-6 max-w-2xl rounded-2xl border border-emerald-100 bg-white/80 p-5 text-left"
        >
          <h4 class="mb-3 font-bold">
            Resultado del envío — {{ sendResults.sent }} OK · {{ sendResults.failed }} fallidos
          </h4>
          <ul class="space-y-1 text-sm">
            <li
              v-for="(r, i) in sendResults.rows"
              :key="`${r.name}-${i}`"
              class="flex items-center gap-2"
            >
              <span>{{ r.ok ? '✅' : '❌' }}</span>
              <span class="font-medium">{{ r.name }}</span>
              <span
                v-if="r.kind === 'backup'"
                class="rounded-full bg-amber-400/20 px-2 py-0.5 text-[10px] font-semibold uppercase text-amber-700"
              >
                plan B
              </span>
              <span class="truncate text-slate-600">({{ r.target }}) — {{ r.detail }}</span>
            </li>
          </ul>
        </div>
      </section>
    </div>
  </div>
</template>
