import { CONFIG } from '../config.js?v=8';
import { escapeHtml } from '../format.js?v=8';
import { renderMascot } from './mascots.js?v=8';

export function renderGuideModal(
  container,
  { data, viewerRole, showDebugInfo, skipAnimation = false, onChangeRole, onClose }
) {
  const { meta } = data;
  const srcs = meta.priceSources || {};
  const rulesText =
    meta?.seasonRules ||
    '日本時間の通常取引終了後の終値・為替レートで集計。';

  const currentRole = viewerRole || 'guest';
  const staticCls = skipAnimation ? ' is-static' : '';

  container.innerHTML = `
    <div class="modal-backdrop${staticCls}" id="guide-backdrop" role="dialog" aria-modal="true" aria-labelledby="guide-title">
      <div class="modal-sheet${staticCls}">
        <div class="modal-header">
          <h2 class="modal-title" id="guide-title">バトルの使い方</h2>
          <button type="button" class="btn-icon-close" id="btn-guide-x" aria-label="閉じる">✕</button>
        </div>

        <div class="modal-body">
          <div class="guide-section">
            <div class="guide-section__title">表示モード切替</div>
            <p class="guide-section__desc">
              自分の名前を選んでおくと「あなた」バッジと初期タブが合います（選ばなくても見られます）。
            </p>
            <div class="role-picker" role="group" aria-label="表示モード切替">
              <button type="button" class="role-picker__btn ${currentRole === 'sogo' ? 'is-active' : ''}" aria-pressed="${currentRole === 'sogo'}" data-role-pick="sogo">
                ${renderMascot('sogo', { mood: 'tie', size: 20 })}
                <span>Sogo</span>
              </button>
              <button type="button" class="role-picker__btn ${currentRole === 'rico' ? 'is-active' : ''}" aria-pressed="${currentRole === 'rico'}" data-role-pick="rico">
                ${renderMascot('rico', { mood: 'tie', size: 20 })}
                <span>Rico</span>
              </button>
              <button type="button" class="role-picker__btn ${currentRole === 'guest' ? 'is-active' : ''}" aria-pressed="${currentRole === 'guest'}" data-role-pick="guest">
                <span>観戦</span>
              </button>
            </div>
          </div>

          <div class="guide-steps">
            <div class="guide-step">
              <div class="guide-step__num">1</div>
              <div>
                <div class="guide-step__title">LINEで約定スクショを送るだけ</div>
                <div class="guide-step__desc">
                  株を売買したら、証券アプリの約定画面スクショと一言メモをSogoにLINE送信！あとは自動で集計されてダッシュボードに反映されます。
                </div>
              </div>
            </div>

            <div class="guide-step">
              <div class="guide-step__num">2</div>
              <div>
                <div class="guide-step__title">ホーム画面に追加すると便利</div>
                <div class="guide-step__desc">
                  Safariの共有ボタン / Chromeのメニューから「ホーム画面に追加」しておくと、WBSを観ながらワンタップで勝敗をチェックできます。
                </div>
              </div>
            </div>

            <div class="guide-step">
              <div class="guide-step__num">3</div>
              <div>
                <div class="guide-step__title">ルール＆決着日（${escapeHtml(meta.endDate || '未定')}）</div>
                <div class="guide-step__desc">
                  お互いに元手10万円スタート！${escapeHtml(rulesText)}
                </div>
              </div>
            </div>
          </div>

          ${
            showDebugInfo
              ? `
            <details class="debug-panel" open>
              <summary class="debug-panel__summary">管理情報（デバッグ用）</summary>
              <div class="debug-panel__body">
                <div>Schema v${escapeHtml(String(meta.schemaVersion || 3))} ・ PWA v${escapeHtml(String(CONFIG.appVersion))} ・ モード: ${escapeHtml(meta.mode || 'live')}</div>
                <div>基準日: ${escapeHtml(meta.asOfDate || '-')} ・ 取引数: ${escapeHtml(String(meta.activeTradesCount ?? 0))}件</div>
                <div>USD/JPY: ${escapeHtml(String(meta.usdjpy || '-'))} ・ 更新: ${escapeHtml(meta.updatedAt || '-')}</div>
                <div>日本株: ${escapeHtml(srcs.jpStockAsOf || '保有なし')} / 米国株: ${escapeHtml(srcs.usStockAsOf || '保有なし')} / 為替: ${escapeHtml(srcs.fxAsOf || '-')}</div>
              </div>
            </details>
          `
              : ''
          }
        </div>

        <div class="modal-footer">
          <button type="button" class="btn-primary" id="btn-guide-close">とじる</button>
        </div>
      </div>
    </div>
  `;

  container.querySelectorAll('[data-role-pick]').forEach((btn) => {
    btn.addEventListener('click', () => {
      onChangeRole(btn.getAttribute('data-role-pick'));
    });
  });

  container.querySelector('#btn-guide-x').addEventListener('click', onClose);
  container.querySelector('#btn-guide-close').addEventListener('click', onClose);
  container.querySelector('#guide-backdrop').addEventListener('click', (e) => {
    if (e.target.id === 'guide-backdrop') onClose();
  });
}
