import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Plus, Trash2, UploadCloud, CheckCircle2, Package, Layers, ArrowRight } from 'lucide-react';
import { apiFetch, getSessionShopId } from '../services/apiClient';

interface StagedProduct {
  localId: string;
  name: string;
  category: string;
  sellingPriceRupees: string;
  costPriceRupees: string;
  mrpRupees: string;
  barcode: string;
  unit: string;
  sticksPerPack: number;
  packsPerBox: number;
  // Step 2 opening stock
  openingQty: string;
  openingBoxes: string;
  openingPacks: string;
  openingSticks: string;
}

interface BulkPreviewResult {
  total_rows: number;
  valid_count: number;
  error_count: number;
  preview_rows: Array<{
    row_number: number;
    name: string;
    name_en?: string;
    category_name?: string;
    unit?: string;
    selling_price_paise: number;
    cost_price_paise?: number;
    mrp_paise?: number | null;
    barcode?: string;
    initial_stock?: number;
  }>;
  error_rows: Array<{ row_number: number; name?: string; error?: string; errors?: string[] }>;
}

const CATEGORIES = [
  'Cigarette',
  'Cold Drink',
  'Chips',
  'Biscuit',
  'Maggi and Snacks',
  'Prepared Food',
  'Chai',
  'Others',
];

const UNITS = ['pc', 'pack', 'kg', 'ltr'];

export const Setup: React.FC = () => {
  const navigate = useNavigate();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [staged, setStaged] = useState<StagedProduct[]>([]);

  // Manual product form state
  const [name, setName] = useState('');
  const [category, setCategory] = useState('Cigarette');
  const [sellingPrice, setSellingPrice] = useState('');
  const [costPrice, setCostPrice] = useState('');
  const [mrp, setMrp] = useState('');
  const [barcode, setBarcode] = useState('');
  const [unit, setUnit] = useState('pack');
  const [sticksPerPack, setSticksPerPack] = useState('20');
  const [packsPerBox, setPacksPerBox] = useState('10');
  const [formError, setFormError] = useState('');

  // Bulk import preview state (zero DB mutations until Finish Setup)
  const [bulkPreview, setBulkPreview] = useState<BulkPreviewResult | null>(null);
  const [bulkLoading, setBulkLoading] = useState(false);
  const [bulkError, setBulkError] = useState('');

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState('');

  const shopId = getSessionShopId();
  const withShop = (path: string) => (shopId ? `${path}?shop_id=${encodeURIComponent(shopId)}` : path);

  const handleAddManualProduct = (e: React.FormEvent) => {
    e.preventDefault();
    setFormError('');
    if (!name.trim()) {
      setFormError('Product name is required.');
      return;
    }
    const sp = parseFloat(sellingPrice);
    if (isNaN(sp) || sp <= 0) {
      setFormError('Selling price must be greater than 0.');
      return;
    }
    const cp = costPrice ? parseFloat(costPrice) : 0;
    if (isNaN(cp) || cp < 0) {
      setFormError('Cost price must be 0 or greater.');
      return;
    }

    setStaged((prev) => [
      ...prev,
      {
        localId: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
        name: name.trim(),
        category,
        sellingPriceRupees: sellingPrice,
        costPriceRupees: costPrice || '0',
        mrpRupees: mrp,
        barcode: barcode.trim(),
        unit,
        sticksPerPack: parseInt(sticksPerPack, 10) || 20,
        packsPerBox: parseInt(packsPerBox, 10) || 10,
        openingQty: '',
        openingBoxes: '',
        openingPacks: '',
        openingSticks: '',
      },
    ]);

    setName('');
    setSellingPrice('');
    setCostPrice('');
    setMrp('');
    setBarcode('');
  };

  const handleBulkFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBulkLoading(true);
    setBulkError('');
    setBulkPreview(null);
    try {
      const formData = new FormData();
      formData.append('file', file);
      const resp = await apiFetch(withShop('/api/inventory/items/bulk-preview/'), {
        method: 'POST',
        body: formData,
      });
      const data = await resp.json();
      if (!resp.ok) {
        setBulkError(data.detail || data.error || 'Failed to parse import file.');
        return;
      }
      setBulkPreview(data);
    } catch {
      setBulkError('Network error while previewing import file.');
    } finally {
      setBulkLoading(false);
    }
  };

  const handleStageBulkRows = () => {
    if (!bulkPreview || bulkPreview.preview_rows.length === 0) return;
    const mapped: StagedProduct[] = bulkPreview.preview_rows.map((row) => ({
      localId: `bulk_${row.row_number}_${Math.random().toString(36).slice(2, 6)}`,
      name: row.name_en || row.name,
      category: row.category_name || 'Others',
      sellingPriceRupees: ((row.selling_price_paise || 0) / 100).toString(),
      costPriceRupees: (((row.cost_price_paise || 0) / 100) || 0).toString(),
      mrpRupees: row.mrp_paise != null ? (row.mrp_paise / 100).toString() : '',
      barcode: row.barcode || '',
      unit: row.unit || 'pc',
      sticksPerPack: 20,
      packsPerBox: 10,
      openingQty: row.initial_stock ? String(row.initial_stock) : '',
      openingBoxes: '',
      openingPacks: '',
      openingSticks: '',
    }));
    setStaged((prev) => [...prev, ...mapped]);
    setBulkPreview(null);
  };

  const updateStaged = (localId: string, patch: Partial<StagedProduct>) => {
    setStaged((prev) => prev.map((p) => (p.localId === localId ? { ...p, ...patch } : p)));
  };

  const removeStaged = (localId: string) => {
    setStaged((prev) => prev.filter((p) => p.localId !== localId));
  };

  const calcSticks = (p: StagedProduct): number => {
    const boxes = parseInt(p.openingBoxes, 10) || 0;
    const packs = parseInt(p.openingPacks, 10) || 0;
    const sticks = parseInt(p.openingSticks, 10) || 0;
    return boxes * p.packsPerBox * p.sticksPerPack + packs * p.sticksPerPack + sticks;
  };

  const calcStockUnits = (p: StagedProduct): number =>
    p.category === 'Cigarette' ? calcSticks(p) : parseInt(p.openingQty, 10) || 0;

  const totalCostValueRupees = staged.reduce((sum, p) => {
    const qty = calcStockUnits(p);
    const cost = parseFloat(p.costPriceRupees) || 0;
    return sum + qty * cost;
  }, 0);

  const handleSkip = () => {
    if (typeof localStorage !== 'undefined') {
      localStorage.setItem('sk_setup_skipped', '1');
    }
    navigate('/');
  };

  const handleFinishSetup = async () => {
    setSubmitting(true);
    setSubmitError('');
    try {
      for (const p of staged) {
        const createResp = await apiFetch(withShop('/api/inventory/items/'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            name_en: p.name,
            category_name: p.category,
            selling_price: p.sellingPriceRupees,
            cost_price: p.costPriceRupees || '0',
            mrp: p.mrpRupees || null,
            barcode: p.barcode || '',
            unit: p.unit,
            sticks_per_pack: p.sticksPerPack,
            packs_per_box: p.packsPerBox,
            is_active: true,
          }),
        });
        const created = await createResp.json();
        if (!createResp.ok) {
          throw new Error(created.detail || created.error || `Failed to save ${p.name}`);
        }

        const qty = calcStockUnits(p);
        if (qty > 0) {
          const costPaise = Math.round((parseFloat(p.costPriceRupees) || 0) * 100);
          if (p.category === 'Cigarette') {
            await apiFetch(withShop(`/api/inventory/items/${created.id}/cigarette-purchase/`), {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                boxes: parseInt(p.openingBoxes, 10) || 0,
                packs: parseInt(p.openingPacks, 10) || 0,
                sticks: parseInt(p.openingSticks, 10) || 0,
                unit_cost_paise: costPaise,
                notes: 'Opening stock (shop setup)',
              }),
            });
          } else {
            await apiFetch(withShop('/api/inventory/stock/adjust/'), {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                item: created.id,
                quantity_delta: qty,
                reason: 'INITIAL_STOCK',
                unit_cost_paise: costPaise,
                notes: 'Opening stock (shop setup)',
              }),
            });
          }
        }
      }

      if (typeof localStorage !== 'undefined') {
        localStorage.setItem('sk_setup_done', '1');
      }
      navigate('/');
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Failed to finish setup.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <div className="border-b border-border pb-4 flex items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">Shop Setup</h1>
          <p className="text-xs sm:text-sm text-muted mt-1">
            Add your initial products and opening stock. Nothing is saved until you confirm.
          </p>
        </div>
        <button
          type="button"
          onClick={handleSkip}
          className="px-3.5 py-2 border border-border rounded-xl text-xs font-bold text-muted hover:text-foreground hover:bg-surfaceHover cursor-pointer"
        >
          Skip for now
        </button>
      </div>

      {/* Stepper */}
      <div className="grid grid-cols-3 gap-2">
        {[
          { num: 1 as const, label: '1. Add products' },
          { num: 2 as const, label: '2. Opening stock' },
          { num: 3 as const, label: '3. Confirm' },
        ].map((s) => (
          <div
            key={s.num}
            className={`px-3 py-2 rounded-xl border text-xs font-bold text-center ${
              step === s.num
                ? 'bg-foreground text-background border-foreground'
                : step > s.num
                  ? 'bg-emerald-50 dark:bg-emerald-950/30 border-emerald-200 dark:border-emerald-900 text-emerald-800 dark:text-emerald-300'
                  : 'bg-surface border-border text-muted'
            }`}
          >
            {s.label}
          </div>
        ))}
      </div>

      {step === 1 && (
        <div className="space-y-5">
          {/* Manual Add Form */}
          <form onSubmit={handleAddManualProduct} className="border border-border bg-surface p-5 rounded-2xl space-y-3.5">
            <div className="flex items-center space-x-2">
              <Package className="w-4 h-4 text-muted" />
              <h2 className="text-sm font-extrabold text-foreground">Add product manually</h2>
            </div>

            {formError && (
              <div className="p-2.5 border border-red-300 dark:border-red-900 bg-red-50 dark:bg-red-950/40 rounded-xl text-xs text-red-700 dark:text-red-300">
                {formError}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="text-xs font-bold text-muted block mb-1">Product Name *</label>
                <input
                  type="text"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Gold Flake Kings"
                  className="w-full h-10 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none"
                />
              </div>
              <div>
                <label className="text-xs font-bold text-muted block mb-1">Category</label>
                <select
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full h-10 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none"
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="text-xs font-bold text-muted block mb-1">Selling Price (₹) *</label>
                <input
                  type="number"
                  step="0.01"
                  value={sellingPrice}
                  onChange={(e) => setSellingPrice(e.target.value)}
                  placeholder="0.00"
                  className="w-full h-10 px-3 border border-border rounded-xl text-sm font-mono bg-background text-foreground outline-none"
                />
              </div>
              <div>
                <label className="text-xs font-bold text-muted block mb-1">Cost Price (₹)</label>
                <input
                  type="number"
                  step="0.01"
                  value={costPrice}
                  onChange={(e) => setCostPrice(e.target.value)}
                  placeholder="0.00"
                  className="w-full h-10 px-3 border border-border rounded-xl text-sm font-mono bg-background text-foreground outline-none"
                />
              </div>
              <div>
                <label className="text-xs font-bold text-muted block mb-1">MRP (₹, Optional)</label>
                <input
                  type="number"
                  step="0.01"
                  value={mrp}
                  onChange={(e) => setMrp(e.target.value)}
                  placeholder="Optional"
                  className="w-full h-10 px-3 border border-border rounded-xl text-sm font-mono bg-background text-foreground outline-none"
                />
              </div>
              <div>
                <label className="text-xs font-bold text-muted block mb-1">Barcode (Optional)</label>
                <input
                  type="text"
                  value={barcode}
                  onChange={(e) => setBarcode(e.target.value)}
                  placeholder="Optional"
                  className="w-full h-10 px-3 border border-border rounded-xl text-sm font-mono bg-background text-foreground outline-none"
                />
              </div>
              <div>
                <label className="text-xs font-bold text-muted block mb-1">Unit</label>
                <select
                  value={unit}
                  onChange={(e) => setUnit(e.target.value)}
                  className="w-full h-10 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none"
                >
                  {UNITS.map((u) => (
                    <option key={u} value={u}>{u}</option>
                  ))}
                </select>
              </div>
              {category === 'Cigarette' && (
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="text-xs font-bold text-muted block mb-1">Sticks / Pack</label>
                    <input
                      type="number"
                      min="1"
                      value={sticksPerPack}
                      onChange={(e) => setSticksPerPack(e.target.value)}
                      className="w-full h-10 px-3 border border-border rounded-xl text-sm font-mono bg-background text-foreground outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-bold text-muted block mb-1">Packs / Box</label>
                    <input
                      type="number"
                      min="1"
                      value={packsPerBox}
                      onChange={(e) => setPacksPerBox(e.target.value)}
                      className="w-full h-10 px-3 border border-border rounded-xl text-sm font-mono bg-background text-foreground outline-none"
                    />
                  </div>
                </div>
              )}
            </div>

            <button
              type="submit"
              className="px-4 h-10 bg-foreground text-background font-bold text-xs rounded-xl inline-flex items-center space-x-1.5 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Add to list</span>
            </button>
          </form>

          {/* Bulk Import with Row-by-Row Preview */}
          <div className="border border-border bg-surface p-5 rounded-2xl space-y-3">
            <div className="flex items-center space-x-2">
              <UploadCloud className="w-4 h-4 text-emerald-600" />
              <h2 className="text-sm font-extrabold text-foreground">Or bulk import CSV / Excel</h2>
            </div>

            <input
              type="file"
              accept=".csv,.xlsx"
              onChange={handleBulkFileChange}
              className="text-xs text-muted file:mr-3 file:py-2 file:px-3 file:rounded-xl file:border file:border-border file:text-xs file:font-bold file:bg-background file:text-foreground cursor-pointer"
            />

            {bulkLoading && <p className="text-xs text-muted">Validating rows...</p>}
            {bulkError && <p className="text-xs text-red-600 dark:text-red-400">{bulkError}</p>}

            {bulkPreview && (
              <div className="space-y-3 border border-border rounded-xl p-3 bg-background">
                <div className="text-xs font-bold text-foreground">
                  Preview: {bulkPreview.valid_count} valid, {bulkPreview.error_count} errors (of {bulkPreview.total_rows} rows)
                </div>

                {bulkPreview.error_rows.length > 0 && (
                  <div className="space-y-1">
                    {bulkPreview.error_rows.map((err) => (
                      <p key={err.row_number} className="text-xs text-red-600 dark:text-red-400">
                        Row {err.row_number}: {err.errors ? err.errors.join(', ') : err.error}
                      </p>
                    ))}
                  </div>
                )}

                {bulkPreview.preview_rows.length > 0 && (
                  <button
                    type="button"
                    onClick={handleStageBulkRows}
                    className="px-4 h-9 bg-primary text-primaryForeground text-xs font-bold rounded-xl cursor-pointer"
                  >
                    Stage {bulkPreview.preview_rows.length} Valid Products
                  </button>
                )}
              </div>
            )}
          </div>

          {/* Staged Products List */}
          {staged.length > 0 && (
            <div className="border border-border bg-surface p-5 rounded-2xl space-y-3">
              <h3 className="text-sm font-extrabold text-foreground">Staged products ({staged.length})</h3>
              <div className="divide-y divide-border">
                {staged.map((p) => (
                  <div key={p.localId} className="py-2.5 flex items-center justify-between gap-2 text-xs">
                    <div>
                      <span className="font-bold text-foreground">{p.name}</span>{' '}
                      <span className="text-muted">({p.category})</span>
                      <div className="text-muted font-mono">
                        Sell ₹{p.sellingPriceRupees} • Cost ₹{p.costPriceRupees} • {p.unit}
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={() => removeStaged(p.localId)}
                      className="p-1.5 text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30 rounded-lg cursor-pointer"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="button"
              disabled={staged.length === 0}
              onClick={() => setStep(2)}
              className="px-5 h-11 bg-primary text-primaryForeground font-bold text-xs rounded-xl inline-flex items-center space-x-2 disabled:opacity-40 cursor-pointer"
            >
              <span>Next: Set Opening Stock</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {step === 2 && (
        <div className="space-y-4">
          <div className="border border-border bg-surface p-5 rounded-2xl space-y-4">
            <div className="flex items-center space-x-2">
              <Layers className="w-4 h-4 text-muted" />
              <h2 className="text-sm font-extrabold text-foreground">Set opening stock</h2>
            </div>

            <div className="space-y-3">
              {staged.map((p) => (
                <div key={p.localId} className="p-3.5 border border-border rounded-xl bg-background space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-bold text-foreground">{p.name}</span>
                    <span className="text-xs text-muted">{p.category}</span>
                  </div>

                  {p.category === 'Cigarette' ? (
                    <div className="space-y-1.5">
                      <div className="grid grid-cols-3 gap-2">
                        <div>
                          <label className="text-[11px] font-bold text-muted block mb-1">Boxes</label>
                          <input
                            type="number"
                            min="0"
                            value={p.openingBoxes}
                            onChange={(e) => updateStaged(p.localId, { openingBoxes: e.target.value })}
                            placeholder="0"
                            className="w-full h-9 px-2.5 border border-border rounded-lg text-xs font-mono bg-surface text-foreground"
                          />
                        </div>
                        <div>
                          <label className="text-[11px] font-bold text-muted block mb-1">Packs</label>
                          <input
                            type="number"
                            min="0"
                            value={p.openingPacks}
                            onChange={(e) => updateStaged(p.localId, { openingPacks: e.target.value })}
                            placeholder="0"
                            className="w-full h-9 px-2.5 border border-border rounded-lg text-xs font-mono bg-surface text-foreground"
                          />
                        </div>
                        <div>
                          <label className="text-[11px] font-bold text-muted block mb-1">Sticks</label>
                          <input
                            type="number"
                            min="0"
                            value={p.openingSticks}
                            onChange={(e) => updateStaged(p.localId, { openingSticks: e.target.value })}
                            placeholder="0"
                            className="w-full h-9 px-2.5 border border-border rounded-lg text-xs font-mono bg-surface text-foreground"
                          />
                        </div>
                      </div>
                      <p className="text-[11px] text-muted font-mono">
                        Total: {calcSticks(p)} sticks ({p.sticksPerPack}/pack, {p.packsPerBox} packs/box)
                      </p>
                    </div>
                  ) : (
                    <div>
                      <label className="text-[11px] font-bold text-muted block mb-1">
                        Opening Quantity ({p.unit})
                      </label>
                      <input
                        type="number"
                        min="0"
                        value={p.openingQty}
                        onChange={(e) => updateStaged(p.localId, { openingQty: e.target.value })}
                        placeholder="0"
                        className="w-full sm:w-44 h-9 px-2.5 border border-border rounded-lg text-xs font-mono bg-surface text-foreground"
                      />
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="flex justify-between">
            <button
              type="button"
              onClick={() => setStep(1)}
              className="px-4 h-10 border border-border rounded-xl text-xs font-bold cursor-pointer"
            >
              ← Back
            </button>
            <button
              type="button"
              onClick={() => setStep(3)}
              className="px-5 h-10 bg-primary text-primaryForeground font-bold text-xs rounded-xl inline-flex items-center space-x-2 cursor-pointer"
            >
              <span>Next: Review &amp; Confirm</span>
              <ArrowRight className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {step === 3 && (
        <div className="space-y-4">
          <div className="border border-border bg-surface p-5 rounded-2xl space-y-4">
            <div className="flex items-center space-x-2">
              <CheckCircle2 className="w-5 h-5 text-emerald-600" />
              <h2 className="text-base font-extrabold text-foreground">Confirm Shop Setup</h2>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="p-4 border border-border rounded-xl bg-background">
                <span className="text-xs text-muted block">Products to create</span>
                <span className="text-2xl font-extrabold font-mono text-foreground">{staged.length}</span>
              </div>
              <div className="p-4 border border-border rounded-xl bg-background">
                <span className="text-xs text-muted block">Total stock value at cost price</span>
                <span className="text-2xl font-extrabold font-mono text-foreground">
                  ₹{totalCostValueRupees.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </span>
              </div>
            </div>

            {submitError && (
              <div className="p-3 border border-red-300 dark:border-red-900 bg-red-50 dark:bg-red-950/40 rounded-xl text-xs text-red-700 dark:text-red-300">
                {submitError}
              </div>
            )}
          </div>

          <div className="flex justify-between">
            <button
              type="button"
              disabled={submitting}
              onClick={() => setStep(2)}
              className="px-4 h-11 border border-border rounded-xl text-xs font-bold cursor-pointer"
            >
              ← Back
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={handleFinishSetup}
              className="px-6 h-11 bg-primary text-primaryForeground font-bold text-sm rounded-xl cursor-pointer disabled:opacity-50"
            >
              {submitting ? 'Saving setup...' : 'Finish setup'}
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
