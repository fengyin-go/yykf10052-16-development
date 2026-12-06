<template>
  <section class="page">
    <header class="page-head">
      <div>
        <h2>证书链交接包办理</h2>
        <p class="page-desc">
          成组接收根号/中间号/末端号三段链：同包号只记一次接收依据，齐备链单独准入入册，
          缺件链进补件清单；补报包获批后纳入原受理边界，回包中断按原交接包号恢复。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-import" type="button" @click="openImport">
          导入交接包
        </button>
        <button class="btn" data-testid="open-supplement" type="button" @click="openSupplement()">
          补件补报
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">交接包总数</span>
        <strong class="stat-value">{{ packages.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">办理中 / 已办结</span>
        <strong class="stat-value">{{ processingCount }} / {{ completedCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待补件末端</span>
        <strong class="stat-value">{{ supplements.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已入册末端</span>
        <strong class="stat-value">{{ registeredCount }}</strong>
      </article>
    </div>

    <div class="tab-bar">
      <button
        v-for="tab in tabs"
        :key="tab.key"
        class="btn"
        type="button"
        :class="ghostClass(tab.key)"
        @click="activeTab = tab.key"
      >
        {{ tab.label }}
      </button>
    </div>

    <!-- 交接包回执 -->
    <div v-if="activeTab === 'package'" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>交接包号</th><th>文件名</th><th>内容指纹</th><th>采纳版本</th>
            <th>回执号</th><th>重复导入</th><th>链数量</th><th>待补件</th>
            <th>已入册</th><th>包状态</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in packages" :key="String(row.id)" :data-status="String(row.包状态)">
            <td>{{ row.交接包号 }}</td>
            <td>{{ row.文件名 }}</td>
            <td>{{ row.内容指纹 }}</td>
            <td>{{ row.采纳版本 || '—' }}</td>
            <td>{{ row.回执号 }}</td>
            <td>{{ row.重复导入次数 }}</td>
            <td>{{ row.链数量 }}</td>
            <td>{{ row.待补件数 }}</td>
            <td>{{ row.已入册数 }}</td>
            <td>{{ row.包状态 }}</td>
            <td class="row-actions">
              <button class="link" type="button" @click="showPackageDetail(row)">链评估</button>
            </td>
          </tr>
          <tr v-if="!packages.length">
            <td colspan="11" class="empty-state">暂无交接包，先导入根/中间/末端成组的交接包</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 末端入册台账 -->
    <div v-else-if="activeTab === 'registry'" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>入册编号</th><th>末端号</th><th>根号</th><th>中间号</th>
            <th>采纳版本</th><th>受理包号</th><th>末次来源包</th><th>状态</th><th>办理</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in registry" :key="String(row.id)" :data-status="String(row.状态)">
            <td>{{ row.入册编号 }}</td>
            <td>{{ row.末端证书号 || '—' }}</td>
            <td>{{ row.根证书号 || '—' }}</td>
            <td>{{ row.中间证书号 || '—' }}</td>
            <td>{{ row.采纳版本 || '—' }}</td>
            <td>{{ row.受理包号 }}</td>
            <td>{{ row.末次来源包号 }}</td>
            <td>{{ row.状态 }}</td>
            <td class="row-actions">
              <button
                v-if="row.状态 === '可入册'"
                class="link" type="button"
                :data-testid="`confirm-${row.链键}`"
                @click="act(confirmChain(String(row.链键)))"
              >入册确认</button>
              <button
                v-if="row.状态 === '可入册' || row.状态 === '已入册'"
                class="link" type="button"
                @click="act(confirmDownstream(String(row.链键)))"
              >下游确认</button>
              <button
                v-if="row.状态 === '可入册'"
                class="link" type="button"
                @click="act(interruptChain(String(row.链键)))"
              >回包中断</button>
              <button
                v-if="row.状态 === '入册中断'"
                class="link" type="button"
                @click="act(resumeChain(String(row.受理包号), String(row.链键)))"
              >按原包号恢复</button>
              <button
                v-if="row.状态 === '待补件'"
                class="link" type="button"
                @click="openSupplement(String(row.链键))"
              >补报</button>
              <button class="link" type="button" @click="openTrace(String(row.链键))">来源追溯</button>
            </td>
          </tr>
          <tr v-if="!registry.length">
            <td colspan="9" class="empty-state">暂无受理末端</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 补件清单 -->
    <div v-else class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>入册编号</th><th>末端号</th><th>缺失段</th><th>状态</th>
            <th>受理包号</th><th>末次来源包</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in supplements" :key="row.入册编号">
            <td>{{ row.入册编号 }}</td>
            <td>{{ row.末端证书号 }}</td>
            <td>{{ row.缺失段.join('、') }}</td>
            <td>{{ row.状态 }}</td>
            <td>{{ row.受理包号 }}</td>
            <td>{{ row.末次来源包号 }}</td>
            <td class="row-actions">
              <button class="link" type="button" @click="openSupplement(row.链键)">补报此链</button>
            </td>
          </tr>
          <tr v-if="!supplements.length">
            <td colspan="7" class="empty-state">补件清单为空，所有受理链均已齐备或入册</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 导入交接包 -->
    <div v-if="showImportModal" class="modal-backdrop" data-testid="import-modal">
      <form class="modal" @submit.prevent="submitImport">
        <h3>导入交接包（根/中间/末端成组接收）</h3>
        <label class="create-field"><span>交接包号 *</span>
          <input v-model="importForm.package_no" data-testid="import-package-no" required />
        </label>
        <label class="create-field"><span>文件名（换名重传仍按同包去重）</span>
          <input v-model="importForm.filename" placeholder="如 P8.p7b" />
        </label>
        <label class="create-field"><span>内容指纹</span>
          <input v-model="importForm.fingerprint" placeholder="留空则默认取交接包号" />
        </label>
        <label class="create-field"><span>默认采纳版本</span>
          <input v-model="importForm.adopted_version" placeholder="如 v1" />
        </label>

        <div v-for="(chain, index) in importForm.chains" :key="index" class="chain-box">
          <div class="chain-box-head">
            <strong>证书链 {{ index + 1 }}</strong>
            <button class="link" type="button" @click="importForm.chains.splice(index, 1)">移除</button>
          </div>
          <div v-for="segName in segmentNames" :key="segName.key" class="seg-row">
            <span class="seg-label">{{ segName.label }}</span>
            <input v-model="chain[segName.key].cert_no" :placeholder="`${segName.label}证书号（缺失留空）`" />
            <input v-model="chain[segName.key].version" placeholder="采纳版本" />
          </div>
        </div>
        <button class="btn" type="button" @click="addImportChain">添加证书链</button>

        <div class="page-actions">
          <button class="btn" type="button" @click="showImportModal = false">取消</button>
          <button class="btn primary" data-testid="submit-import" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认导入' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 补件补报 -->
    <div v-if="showSupplementModal" class="modal-backdrop" data-testid="supplement-modal">
      <form class="modal" @submit.prevent="submitSupplement">
        <h3>补件补报（获批后纳入原受理包）</h3>
        <label class="create-field"><span>补件包号 *（如 P9）</span>
          <input v-model="supplementForm.package_no" required />
        </label>
        <label class="create-field"><span>原受理包号 *（如 P8）</span>
          <input v-model="supplementForm.target_package_no" required />
        </label>
        <label class="create-field checkbox-field">
          <input v-model="supplementForm.approved" type="checkbox" />
          <span>机构补报已获批准，证书可纳入受理边界</span>
        </label>
        <div class="chain-box">
          <div class="chain-box-head"><strong>补报的证书链</strong></div>
          <label class="create-field"><span>目标链键（末端证书号）*</span>
            <input v-model="supplementForm.chain_key" required placeholder="如 C3" />
          </label>
          <div v-for="segName in segmentNames" :key="segName.key" class="seg-row">
            <span class="seg-label">{{ segName.label }}</span>
            <input v-model="supplementForm[segName.key].cert_no" :placeholder="`补报的${segName.label}证书号（不补留空）`" />
            <input v-model="supplementForm[segName.key].version" placeholder="采纳版本" />
          </div>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="showSupplementModal = false">取消</button>
          <button class="btn primary" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认补报' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 明细 / 追溯 -->
    <div v-if="detail" class="modal-backdrop" data-testid="detail-modal">
      <div class="modal">
        <h3>{{ detailTitle }}</h3>
        <pre class="detail-json">{{ detail }}</pre>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="detail = ''">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>交接包 {{ packages.length }} 个 · 受理末端 {{ registry.length }} 条 · 待补件 {{ supplements.length }} 条</span>
      <span v-if="message" :class="messageOk ? 'ok-text' : 'error-text'">{{ message }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import {
  confirmChain,
  confirmDownstream,
  fetchSupplements,
  importPackage,
  interruptChain,
  resumeChain,
  supplementPackage,
  traceChain,
  type ChainInput,
  type HandoffResult,
} from '@/api/handoff'
import type { EntryRow } from '@/data/types'

type PackageRow = EntryRow & {
  交接包号: string
  文件名: string
  内容指纹: string
  采纳版本: string
  回执号: string
  重复导入次数: number
  链数量: number
  待补件数: number
  已入册数: number
  包状态: string
  链评估?: unknown
  补件清单?: unknown
}

type RegistryRow = EntryRow & {
  入册编号: string
  链键: string
  根证书号: string
  中间证书号: string
  末端证书号: string
  采纳版本: string
  来源交接包号: string
  受理包号: string
  末次来源包号: string
  状态: string
  缺失段?: string[]
}

type SupplementRow = {
  入册编号: string
  链键: string
  末端证书号: string
  状态: string
  缺失段: string[]
  受理包号: string
  末次来源包号: string
}

type SegmentForm = { cert_no: string; version: string }

const emptySegment = (): SegmentForm => ({ cert_no: '', version: '' })
const segmentNames = [
  { key: 'root' as const, label: '根号' },
  { key: 'intermediate' as const, label: '中间号' },
  { key: 'end' as const, label: '末端号' },
]

const packages = ref<PackageRow[]>([])
const registry = ref<RegistryRow[]>([])
const supplements = ref<SupplementRow[]>([])
const activeTab = ref<'package' | 'registry' | 'supplement'>('package')
const tabs = [
  { key: 'package' as const, label: '交接包回执' },
  { key: 'registry' as const, label: '末端入册台账' },
  { key: 'supplement' as const, label: '补件清单' },
]

const message = ref('')
const messageOk = ref(false)
const submitting = ref(false)
const detail = ref('')
const detailTitle = ref('')

const showImportModal = ref(false)
const showSupplementModal = ref(false)

const makeImportChain = (): ChainInput => ({
  root: emptySegment(),
  intermediate: emptySegment(),
  end: emptySegment(),
})
const importForm = ref<{
  package_no: string
  filename: string
  fingerprint: string
  adopted_version: string
  chains: ChainInput[]
}>({
  package_no: '', filename: '', fingerprint: '', adopted_version: '', chains: [makeImportChain()],
})

const supplementForm = ref<{
  package_no: string
  target_package_no: string
  approved: boolean
  chain_key: string
  root: SegmentForm
  intermediate: SegmentForm
  end: SegmentForm
}>({
  package_no: '', target_package_no: '', approved: true, chain_key: '',
  root: emptySegment(), intermediate: emptySegment(), end: emptySegment(),
})

const processingCount = computed(() => packages.value.filter((row) => row.包状态 === '办理中').length)
const completedCount = computed(() => packages.value.filter((row) => row.包状态 === '已办结').length)
const registeredCount = computed(() => registry.value.filter((row) => row.状态 === '已入册').length)

function ghostClass(tab: string): Record<string, boolean> {
  return { ghost: activeTab.value !== tab, primary: activeTab.value === tab }
}

function notify(ok: boolean, text: string) {
  messageOk.value = ok
  message.value = text
}

async function act(promise: Promise<HandoffResult>) {
  try {
    const result = await promise
    notify(result.ok, result.message)
    await reload()
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '操作失败')
  }
}

async function reload() {
  try {
    const packagePage = await listEntries('handoff')
    packages.value = packagePage.items as PackageRow[]
    const registryPage = await listEntries('chain_registry')
    registry.value = registryPage.items as RegistryRow[]
    const supplementResult = await fetchSupplements()
    supplements.value = (supplementResult.data ?? []) as SupplementRow[]
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '数据读取失败')
  }
}

function addImportChain() {
  importForm.value.chains.push(makeImportChain())
}

function openImport() {
  importForm.value = {
    package_no: '', filename: '', fingerprint: '', adopted_version: '', chains: [makeImportChain()],
  }
  message.value = ''
  showImportModal.value = true
}

function openSupplement(chainKey = '') {
  const target = registry.value.find((row) => String(row.链键) === chainKey)
  supplementForm.value = {
    package_no: '',
    target_package_no: target ? String(target.受理包号) : '',
    approved: true,
    chain_key: chainKey,
    root: emptySegment(),
    intermediate: emptySegment(),
    end: emptySegment(),
  }
  message.value = ''
  showSupplementModal.value = true
}

async function submitImport() {
  submitting.value = true
  try {
    const form = importForm.value
    const result = await importPackage({
      package_no: form.package_no,
      filename: form.filename || undefined,
      fingerprint: form.fingerprint || undefined,
      adopted_version: form.adopted_version || undefined,
      chains: form.chains,
    })
    notify(result.ok, result.message)
    if (result.ok) {
      showImportModal.value = false
      await reload()
    }
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '导入失败')
  } finally {
    submitting.value = false
  }
}

async function submitSupplement() {
  submitting.value = true
  try {
    const form = supplementForm.value
    const result = await supplementPackage({
      package_no: form.package_no,
      target_package_no: form.target_package_no,
      approved: form.approved,
      chains: [{
        chain_key: form.chain_key,
        root: form.root,
        intermediate: form.intermediate,
        end: form.end,
      }],
    })
    notify(result.ok, result.message)
    if (result.ok) {
      showSupplementModal.value = false
      await reload()
    }
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '补报失败')
  } finally {
    submitting.value = false
  }
}

function showPackageDetail(row: PackageRow) {
  detailTitle.value = `交接包 ${row.交接包号} 的链评估与补件清单`
  detail.value = JSON.stringify(
    { 链评估: row.链评估 ?? [], 补件清单: row.补件清单 ?? [] },
    null,
    2,
  )
}

async function openTrace(chainKey: string) {
  try {
    const result = await traceChain(chainKey)
    if (!result.ok || !result.data) {
      notify(false, result.message)
      return
    }
    detailTitle.value = `末端 ${chainKey} 来源追溯`
    detail.value = JSON.stringify(result.data, null, 2)
  } catch (error) {
    notify(false, error instanceof Error ? error.message : '追溯失败')
  }
}

onMounted(reload)
</script>

<style scoped>
.tab-bar { display: flex; gap: 8px; margin-bottom: 12px; }
.chain-box { border: 1px solid var(--border); border-radius: 8px; padding: 10px; margin-bottom: 10px; }
.chain-box-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.seg-row { display: grid; grid-template-columns: 64px 1fr 120px; gap: 8px; margin-bottom: 6px; }
.seg-label { font-size: 12px; color: var(--muted); line-height: 30px; }
.seg-row input { border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
.checkbox-field { display: flex; align-items: center; gap: 8px; }
.checkbox-field input { width: auto; }
.detail-json { max-height: 360px; overflow: auto; background: #f8fafc; border: 1px solid var(--border);
  border-radius: 8px; padding: 10px; font-size: 12px; }
.ok-text { color: #027a48; }
</style>
