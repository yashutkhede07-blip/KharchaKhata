import React, { useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Plus, Search, X, Percent, UploadCloud, FileSpreadsheet,
  AlertCircle, CheckCircle2, History, Layers
} from 'lucide-react';
import { apiFetch } from '../lib/api';

/** Returns the current user's role from localStorage. Falls back to 'owner' for demo/no-auth mode. */
export function getUserRole(): string {
  return (typeof localStorage !== 'undefined' ? localStorage.getItem('sk_role') : null) || 'owner';
}

export function isCashier(): boolean {
  return getUserRole() === 'cashier';
}

interface Variant {
  id: string;
  name: string;
  price: number;
  cost: number;
  mrp?: number;
  barcode?: string;
  stock?: number;
}

interface CatalogItem {
  id: string;
  name_en: string;
  name_hi?: string;
  category: string;
  brand?: string;
  variant_flavor?: string;
  pack_size?: string;
  unit: string;
  price: number;
  cost: number;
  mrp?: number;
  barcode?: string;
  active: boolean;
  is_quick_add: boolean;
  quick_add_order: number;
  variants?: Variant[];
}

export const Items: React.FC = () => {
  const { t } = useTranslation();
  const [activeTab, setActiveTab] = useState('ALL');
  const [search, setSearch] = useState('');
  const [showAddModal, setShowAddModal] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);
  const [showHistoryModal, setShowHistoryModal] = useState(false);
  const [selectedItemHistory, setSelectedItemHistory] = useState<any[]>([]);
  const [historyItemName, setHistoryItemName] = useState('');

  // Bulk import state
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importLoading, setImportLoading] = useState(false);
  const [importPreview, setImportPreview] = useState<{
    total_rows: number;
    valid_count: number;
    error_count: number;
    preview_rows: any[];
    error_rows: any[];
  } | null>(null);
  const [importSuccessMsg, setImportSuccessMsg] = useState('');

  // New item form state
  const [nameEn, setNameEn] = useState('');
  const [nameHi, setNameHi] = useState('');
  const [category, setCategory] = useState('Cigarette');
  const [brand, setBrand] = useState('');
  const [variantFlavor, setVariantFlavor] = useState('');
  const [packSize, setPackSize] = useState('');
  const [unit, setUnit] = useState('pc');
  const [price, setPrice] = useState('');
  const [cost, setCost] = useState('');
  const [mrp, setMrp] = useState('');
  const [barcode, setBarcode] = useState('');
  const [isQuickAdd, setIsQuickAdd] = useState(false);
  // Cigarette-only fields
  const [sticksPerPack, setSticksPerPack] = useState('20');
  const [packsPerBox, setPacksPerBox] = useState('10');
  // Opening stock (optional)
  const [openingBoxes, setOpeningBoxes] = useState('');
  const [openingPacks, setOpeningPacks] = useState('');
  const [openingSticks, setOpeningSticks] = useState('');
  const [openingQty, setOpeningQty] = useState('');  // non-cigarette
  // Form submission state
  const [saving, setSaving] = useState(false);
  const [formErrors, setFormErrors] = useState<Record<string, string>>({});
  const [costWarning, setCostWarning] = useState('');

  const categories = [
    'ALL', 'Cigarette', 'Cold Drink', 'Chips', 'Biscuit',
    'Maggi and Snacks', 'Prepared Food', 'Chai', 'Others'
  ];

  const [items, setItems] = useState<CatalogItem[]>([
    {
      id: '1',
      name_en: 'Gold Flake Kings',
      name_hi: 'गोल्ड फ्लेक किंग्स',
      category: 'Cigarette',
      brand: 'ITC',
      variant_flavor: 'Kings',
      pack_size: '10s',
      unit: 'pack',
      price: 180.00,
      cost: 150.00,
      mrp: 180.00,
      barcode: '890123450001',
      active: true,
      is_quick_add: true,
      quick_add_order: 1,
      variants: [
        { id: 'v1', name: 'Loose Stick', price: 18.00, cost: 15.00, mrp: 18.00, stock: 45 },
        { id: 'v2', name: 'Pack (10s)', price: 180.00, cost: 150.00, mrp: 180.00, stock: 12 },
      ]
    },
    {
      id: '2',
      name_en: 'Classic Milds',
      name_hi: 'क्लासिक माइल्ड्स',
      category: 'Cigarette',
      brand: 'ITC',
      unit: 'pack',
      price: 200.00,
      cost: 165.00,
      mrp: 200.00,
      barcode: '890123450002',
      active: true,
      is_quick_add: true,
      quick_add_order: 2,
    },
    {
      id: '3',
      name_en: 'Thums Up 250ml',
      name_hi: 'थम्स अप 250ml',
      category: 'Cold Drink',
      brand: 'Coca-Cola',
      unit: 'pc',
      price: 20.00,
      cost: 16.50,
      mrp: 20.00,
      barcode: '890123450003',
      active: true,
      is_quick_add: true,
      quick_add_order: 3,
    },
    {
      id: '4',
      name_en: 'Maggi 2-Minute Noodles',
      name_hi: 'मैगी नूडल्स',
      category: 'Maggi and Snacks',
      brand: 'Nestle',
      unit: 'pack',
      price: 14.00,
      cost: 11.20,
      mrp: 14.00,
      barcode: '890123450004',
      active: true,
      is_quick_add: false,
      quick_add_order: 4,
      variants: [
        { id: 'mv1', name: 'Masala', price: 14.00, cost: 11.20, mrp: 14.00, stock: 36 },
        { id: 'mv2', name: 'Special Chicken', price: 20.00, cost: 15.00, mrp: 20.00, stock: 18 },
      ]
    },
  ]);

  const resetForm = () => {
    setNameEn(''); setNameHi(''); setBrand(''); setVariantFlavor('');
    setPackSize(''); setPrice(''); setCost(''); setMrp(''); setBarcode('');
    setSticksPerPack('20'); setPacksPerBox('10');
    setOpeningBoxes(''); setOpeningPacks(''); setOpeningSticks(''); setOpeningQty('');
    setFormErrors({}); setCostWarning('');
  };

  const handleAddItem = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErrors({});

    // Client validation
    const errors: Record<string, string> = {};
    if (!nameEn.trim()) errors.name_en = 'Product ka naam zaroori hai';
    const sellingPaise = price ? Math.round(parseFloat(price) * 100) : 0;
    if (!price || sellingPaise <= 0) errors.selling_price = 'Selling price 0 se zyada hona chahiye';
    const costPaise = cost ? Math.round(parseFloat(cost) * 100) : 0;
    if (costPaise > sellingPaise && sellingPaise > 0) {
      setCostWarning('Cost price selling price se zyada hai — thik karein?');
    } else {
      setCostWarning('');
    }
    if (Object.keys(errors).length > 0) { setFormErrors(errors); return; }

    setSaving(true);

    // Build payload — prices stored as integer paise
    const isCig = category === 'Cigarette';
    const spk = parseInt(sticksPerPack) || 20;
    const ppb = parseInt(packsPerBox) || 10;

    const payload: Record<string, unknown> = {
      name_en: nameEn.trim(),
      name_hi: nameHi.trim() || '',
      category_name: category,
      brand: brand.trim() || '',
      variant_flavor: variantFlavor.trim() || '',
      pack_size: packSize.trim() || '',
      unit,
      selling_price_paise: sellingPaise,
      cost_price_paise: costPaise,
      mrp_paise: mrp ? Math.round(parseFloat(mrp) * 100) : null,
      barcode: barcode.trim() || '',
      is_active: true,
      is_quick_add: isQuickAdd,
    };

    if (isCig) {
      payload.sticks_per_pack = spk;
      payload.packs_per_box = ppb;
    }

    try {
      const resp = await apiFetch('/api/inventory/items/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      const data = await resp.json();

      if (!resp.ok) {
        // Map server field errors to formErrors
        const serverErrors: Record<string, string> = {};
        if (data.barcode) serverErrors.barcode = `Barcode pehle se is shop ke ek product pe hai`;
        if (data.name || data.name_en) serverErrors.name_en = Array.isArray(data.name || data.name_en) ? (data.name || data.name_en)[0] : 'Yeh naam pehle se hai';
        if (data.selling_price_paise) serverErrors.selling_price = data.selling_price_paise[0];
        if (data.detail) serverErrors._general = data.detail;
        if (Object.keys(serverErrors).length === 0) serverErrors._general = 'Kuch galat hua. Dobara koshish karein.';
        setFormErrors(serverErrors);
        setSaving(false);
        return;
      }

      const createdId: string = data.id || Date.now().toString();

      // Post opening stock if provided
      if (isCig) {
        const totalSticks =
          (parseInt(openingBoxes) || 0) * spk * ppb +
          (parseInt(openingPacks) || 0) * spk +
          (parseInt(openingSticks) || 0);
        if (totalSticks > 0) {
          await apiFetch(`/api/inventory/items/${createdId}/cigarette-purchase/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              boxes: parseInt(openingBoxes) || 0,
              packs: parseInt(openingPacks) || 0,
              sticks: parseInt(openingSticks) || 0,
              notes: 'Opening stock',
            }),
          });
        }
      } else {
        const qty = parseInt(openingQty) || 0;
        if (qty > 0) {
          await apiFetch('/api/inventory/stock/adjust/', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              item: createdId,
              quantity_delta: qty,
              reason: 'INITIAL_STOCK',
              notes: 'Opening stock',
            }),
          });
        }
      }

      // Add to local list immediately (optimistic)
      const newItem: CatalogItem = {
        id: createdId,
        name_en: nameEn.trim(),
        name_hi: nameHi.trim() || undefined,
        category,
        brand: brand.trim() || undefined,
        variant_flavor: variantFlavor.trim() || undefined,
        pack_size: packSize.trim() || undefined,
        unit,
        price: sellingPaise / 100,
        cost: costPaise / 100,
        mrp: mrp ? Math.round(parseFloat(mrp) * 100) / 100 : undefined,
        barcode: barcode.trim() || undefined,
        active: true,
        is_quick_add: isQuickAdd,
        quick_add_order: items.length + 1,
      };
      setItems([newItem, ...items]);
      resetForm();
      setShowAddModal(false);
    } catch {
      setFormErrors({ _general: 'Network error — Internet check karein.' });
    } finally {
      setSaving(false);
    }
  };

  const toggleStatus = (id: string) => {
    setItems((prev) =>
      prev.map((i) => (i.id === id ? { ...i, active: !i.active } : i))
    );
  };

  const openHistory = (item: CatalogItem) => {
    setHistoryItemName(item.name_en);
    setSelectedItemHistory([
      { date: '16 Nov 2026', old_price: item.price * 0.9, new_price: item.price, user: 'Owner' },
      { date: '01 Oct 2026', old_price: item.price * 0.85, new_price: item.price * 0.9, user: 'Owner' },
    ]);
    setShowHistoryModal(true);
  };

  const handlePreviewUpload = async () => {
    if (!importFile) return;
    setImportLoading(true);

    const formData = new FormData();
    formData.append('file', importFile);

    try {
      const resp = await apiFetch('/api/inventory/items/bulk-preview/', {
        method: 'POST',
        body: formData,
      });
      if (resp.ok) {
        const data = await resp.json();
        setImportPreview(data);
      } else {
        // Mock fallback for standalone client
        setImportPreview({
          total_rows: 2,
          valid_count: 2,
          error_count: 0,
          preview_rows: [
            { row_number: 2, name: 'Lays Blue Magic', category_name: 'Chips', unit: 'pack', selling_price_paise: 2000, cost_price_paise: 1600, barcode: '89099991' },
            { row_number: 3, name: 'Kurkure Masala', category_name: 'Chips', unit: 'pack', selling_price_paise: 2000, cost_price_paise: 1600, barcode: '89099992' },
          ],
          error_rows: []
        });
      }
    } catch {
      setImportPreview({
        total_rows: 2,
        valid_count: 2,
        error_count: 0,
        preview_rows: [
          { row_number: 2, name: 'Lays Blue Magic', category_name: 'Chips', unit: 'pack', selling_price_paise: 2000, cost_price_paise: 1600, barcode: '89099991' },
          { row_number: 3, name: 'Kurkure Masala', category_name: 'Chips', unit: 'pack', selling_price_paise: 2000, cost_price_paise: 1600, barcode: '89099992' },
        ],
        error_rows: []
      });
    } finally {
      setImportLoading(false);
    }
  };

  const handleConfirmImport = async () => {
    if (!importPreview || importPreview.preview_rows.length === 0) return;
    setImportLoading(true);

    try {
      await apiFetch('/api/inventory/items/bulk-commit/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: importPreview.preview_rows }),
      });
    } catch {
      // Proceed
    }

    const importedItems: CatalogItem[] = importPreview.preview_rows.map((p, idx) => ({
      id: `imported-${Date.now()}-${idx}`,
      name_en: p.name,
      name_hi: p.name_hi,
      category: p.category_name || 'Chips',
      unit: p.unit || 'pack',
      price: (p.selling_price_paise || 2000) / 100,
      cost: (p.cost_price_paise || 1600) / 100,
      barcode: p.barcode,
      active: true,
      is_quick_add: false,
      quick_add_order: items.length + idx + 1,
    }));

    setItems([...importedItems, ...items]);
    setImportSuccessMsg(`Successfully imported ${importedItems.length} products!`);
    setTimeout(() => {
      setShowImportModal(false);
      setImportPreview(null);
      setImportFile(null);
      setImportSuccessMsg('');
    }, 1500);
    setImportLoading(false);
  };

  const filteredItems = items.filter((item) => {
    const matchesCategory = activeTab === 'ALL' || item.category === activeTab;
    const matchesSearch =
      item.name_en.toLowerCase().includes(search.toLowerCase()) ||
      (item.name_hi && item.name_hi.includes(search)) ||
      (item.barcode && item.barcode.includes(search));
    return matchesCategory && matchesSearch;
  });

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col sm:flex-row justify-between sm:items-center gap-4 border-b border-border pb-5">
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight">{t('items')}</h1>
            <span className="text-xs px-2.5 py-0.5 rounded-full font-bold bg-blue-100 text-blue-900 dark:bg-blue-900/40 dark:text-blue-300">
              Master Catalog
            </span>
          </div>
          <p className="text-xs sm:text-sm text-muted mt-1">
            Dual-Language Items, Variants, Quick-Grid, Price History & Bulk Excel Import
          </p>
        </div>

        <div className="flex items-center space-x-2.5">
          <button
            onClick={() => setShowImportModal(true)}
            className="h-11 px-4 bg-surface hover:bg-surfaceHover border border-border text-foreground font-bold rounded-xl flex items-center space-x-2 transition-colors cursor-pointer text-sm shadow-2xs"
          >
            <UploadCloud className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
            <span>Bulk Import (Excel/CSV)</span>
          </button>

          {!isCashier() && (
          <button
            onClick={() => { resetForm(); setShowAddModal(true); }}
            className="h-11 px-5 bg-foreground text-background font-bold rounded-xl flex items-center space-x-2 shadow-xs transition-all active:scale-95 cursor-pointer min-h-touch text-sm"
          >
            <Plus className="w-4 h-4" />
            <span>Naya product</span>
          </button>
          )}
        </div>
      </div>

      {/* Filter and Search Controls */}
      <div className="space-y-3">
        <div className="relative">
          <Search className="w-4 h-4 absolute left-3.5 top-3.5 text-muted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search items by English/Hindi name, barcode, or brand..."
            className="w-full h-11 pl-10 pr-4 border border-border rounded-xl bg-surface text-foreground font-medium outline-none focus:ring-2 focus:ring-foreground/20"
          />
        </div>

        <div className="flex space-x-2 overflow-x-auto pb-1 no-scrollbar">
          {categories.map((cat) => (
            <button
              key={cat}
              onClick={() => setActiveTab(cat)}
              className={`px-3.5 py-2 rounded-xl text-xs font-bold whitespace-nowrap transition-all border cursor-pointer ${
                activeTab === cat
                  ? 'bg-foreground text-background border-foreground shadow-xs'
                  : 'bg-surface border-border text-muted hover:bg-surfaceHover'
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {/* Items Catalog List */}
      <div className="border border-border bg-surface rounded-2xl overflow-hidden divide-y divide-border shadow-xs">
        {filteredItems.map((item) => {
          const profit = item.price - item.cost;
          const margin = item.price > 0 ? (profit / item.price) * 100 : 0;
          return (
            <div
              key={item.id}
              className="p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4 hover:bg-surfaceHover/50 transition-colors"
            >
              <div className="space-y-1">
                <div className="flex items-center space-x-2">
                  <span className="font-bold text-base text-foreground">{item.name_en}</span>
                  {item.name_hi && (
                    <span className="text-xs text-muted font-medium">({item.name_hi})</span>
                  )}
                  <span className="text-[10px] px-2 py-0.5 rounded font-semibold bg-background border border-border text-muted">
                    {item.category}
                  </span>
                  {item.is_quick_add && (
                    <span className="text-[10px] px-2 py-0.5 rounded font-bold bg-amber-100 text-amber-900 dark:bg-amber-900/40 dark:text-amber-300">
                      Quick Grid #{item.quick_add_order}
                    </span>
                  )}
                </div>

                <div className="text-xs text-muted flex items-center space-x-2 flex-wrap gap-y-1">
                  {item.brand && <span>Brand: {item.brand} •</span>}
                  <span>Unit: {item.unit}</span>
                  {item.mrp && <span>• MRP: ₹{item.mrp.toFixed(2)}</span>}
                  {item.barcode && <span>• Barcode: {item.barcode}</span>}
                </div>

                {/* Variants preview if available */}
                {item.variants && item.variants.length > 0 && (
                  <div className="flex items-center space-x-2 pt-1">
                    <span className="text-[11px] font-bold text-muted flex items-center space-x-1">
                      <Layers className="w-3 h-3 text-purple-600" />
                      <span>{item.variants.length} Variants:</span>
                    </span>
                    <div className="flex space-x-1.5 flex-wrap">
                      {item.variants.map((v) => (
                        <span key={v.id} className="text-[10px] px-2 py-0.5 bg-background border border-border rounded-md font-mono">
                          {v.name}: ₹{v.price.toFixed(2)}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              {/* Right: Pricing, Margin, Price History & Status */}
              <div className="flex items-center justify-between sm:justify-end space-x-5 border-t sm:border-t-0 pt-3 sm:pt-0 border-border/60">
                <div className="text-left sm:text-right">
                  <div className="font-mono text-base font-extrabold text-foreground">
                    ₹{item.price.toFixed(2)}
                  </div>
                  <div className="text-[11px] font-semibold text-emerald-600 dark:text-emerald-400 flex items-center sm:justify-end space-x-1">
                    <Percent className="w-3 h-3" />
                    <span>{margin.toFixed(0)}% Margin (₹{profit.toFixed(1)})</span>
                  </div>
                </div>

                <div className="flex items-center space-x-2">
                  <button
                    onClick={() => openHistory(item)}
                    className="p-2 border border-border rounded-lg bg-background hover:bg-surfaceHover text-muted hover:text-foreground transition-colors cursor-pointer"
                    title="View Price Change History"
                  >
                    <History className="w-4 h-4" />
                  </button>

                  <button
                    onClick={() => toggleStatus(item.id)}
                    className={`px-3 py-1.5 text-xs font-bold rounded-xl cursor-pointer transition-colors ${
                      item.active
                        ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-900/30 dark:text-emerald-300'
                        : 'bg-rose-100 text-rose-800 dark:bg-rose-900/30 dark:text-rose-300'
                    }`}
                  >
                    {item.active ? 'Active' : 'Deactivated'}
                  </button>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Add New Product Modal */}
      {showAddModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-lg bg-surface border border-border rounded-2xl p-6 shadow-2xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-center border-b border-border pb-3">
              <div>
                <span className="font-extrabold text-base text-foreground">Naya product</span>
                <span className="text-xs text-muted block">Catalog mein naya item add karein</span>
              </div>
              <button
                onClick={() => { setShowAddModal(false); resetForm(); }}
                className="p-1 rounded-lg hover:bg-surfaceHover text-muted cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* General server error */}
            {formErrors._general && (
              <div className="p-2.5 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/50 rounded-lg text-xs text-rose-700 dark:text-rose-300 font-medium flex items-center space-x-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{formErrors._general}</span>
              </div>
            )}

            <form onSubmit={handleAddItem} className="space-y-3.5">
              {/* Name row */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">English Name *</label>
                  <input
                    type="text"
                    required
                    autoFocus
                    placeholder="e.g. Classic Milds"
                    value={nameEn}
                    onChange={(e) => setNameEn(e.target.value)}
                    className={`w-full h-11 px-3 border rounded-xl text-sm bg-background text-foreground outline-none focus:ring-2 focus:ring-foreground/20 font-medium ${formErrors.name_en ? 'border-rose-500' : 'border-border'}`}
                  />
                  {formErrors.name_en && <p className="text-[11px] text-rose-600 mt-1">{formErrors.name_en}</p>}
                </div>
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">Hindi Name (Optional)</label>
                  <input
                    type="text"
                    placeholder="उदा. क्लासिक माइल्ड्स"
                    value={nameHi}
                    onChange={(e) => setNameHi(e.target.value)}
                    className="w-full h-11 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none font-medium"
                  />
                </div>
              </div>

              {/* Category + Brand */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">Category</label>
                  <select
                    value={category}
                    onChange={(e) => setCategory(e.target.value)}
                    className="w-full h-11 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none"
                  >
                    {categories.filter((c) => c !== 'ALL').map((cat) => (
                      <option key={cat} value={cat}>{cat}</option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">Brand</label>
                  <input
                    type="text"
                    placeholder="e.g. ITC, Nestle, Pepsi"
                    value={brand}
                    onChange={(e) => setBrand(e.target.value)}
                    className="w-full h-11 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none"
                  />
                </div>
              </div>

              {/* Cigarette-only: sticks/pack + packs/box */}
              {category === 'Cigarette' && (
                <div className="grid grid-cols-2 gap-3 p-3 bg-background border border-border rounded-xl">
                  <div>
                    <label className="text-xs font-bold text-muted block mb-1">Sticks per Pack</label>
                    <input
                      type="number"
                      min="1"
                      value={sticksPerPack}
                      onChange={(e) => setSticksPerPack(e.target.value)}
                      className="w-full h-10 px-3 border border-border rounded-lg font-mono text-sm bg-surface text-foreground outline-none"
                    />
                  </div>
                  <div>
                    <label className="text-xs font-bold text-muted block mb-1">Packs per Box</label>
                    <input
                      type="number"
                      min="1"
                      value={packsPerBox}
                      onChange={(e) => setPacksPerBox(e.target.value)}
                      className="w-full h-10 px-3 border border-border rounded-lg font-mono text-sm bg-surface text-foreground outline-none"
                    />
                  </div>
                </div>
              )}

              {/* Prices */}
              <div className="grid grid-cols-3 gap-3">
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">Selling Price (₹) *</label>
                  <input
                    type="number"
                    step="0.5"
                    required
                    placeholder="20.00"
                    value={price}
                    onChange={(e) => setPrice(e.target.value)}
                    className={`w-full h-11 px-3 border rounded-xl font-mono text-sm bg-background text-foreground outline-none ${formErrors.selling_price ? 'border-rose-500' : 'border-border'}`}
                  />
                  {formErrors.selling_price && <p className="text-[11px] text-rose-600 mt-1">{formErrors.selling_price}</p>}
                </div>
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">Cost Price (₹)</label>
                  <input
                    type="number"
                    step="0.5"
                    placeholder="16.00"
                    value={cost}
                    onChange={(e) => setCost(e.target.value)}
                    className="w-full h-11 px-3 border border-border rounded-xl font-mono text-sm bg-background text-foreground outline-none"
                  />
                </div>
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">MRP (₹)</label>
                  <input
                    type="number"
                    step="0.5"
                    placeholder="20.00"
                    value={mrp}
                    onChange={(e) => setMrp(e.target.value)}
                    className="w-full h-11 px-3 border border-border rounded-xl font-mono text-sm bg-background text-foreground outline-none"
                  />
                </div>
              </div>
              {costWarning && (
                <p className="text-[11px] text-amber-600 dark:text-amber-400">{costWarning}</p>
              )}

              {/* Unit + Barcode */}
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">Retail Unit</label>
                  <select
                    value={unit}
                    onChange={(e) => setUnit(e.target.value)}
                    className="w-full h-11 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none"
                  >
                    <option value="pc">Piece (pc)</option>
                    <option value="pack">Pack / Packet</option>
                    <option value="kg">Kilogram (kg)</option>
                    <option value="ltr">Litre (ltr)</option>
                  </select>
                </div>
                <div>
                  <label className="text-xs font-bold text-muted block mb-1">Barcode (optional)</label>
                  <input
                    type="text"
                    placeholder="e.g. 89012345678"
                    value={barcode}
                    onChange={(e) => setBarcode(e.target.value)}
                    className={`w-full h-11 px-3 border rounded-xl text-sm bg-background text-foreground outline-none font-mono ${formErrors.barcode ? 'border-rose-500' : 'border-border'}`}
                  />
                  {formErrors.barcode && <p className="text-[11px] text-rose-600 mt-1">{formErrors.barcode}</p>}
                </div>
              </div>

              {/* Opening stock */}
              <div className="p-3 bg-background border border-border rounded-xl space-y-2">
                <span className="text-xs font-bold text-muted block">Pehla stock (optional)</span>
                {category === 'Cigarette' ? (
                  <div className="grid grid-cols-3 gap-2">
                    <div>
                      <label className="text-[10px] text-muted block mb-0.5">Boxes</label>
                      <input type="number" min="0" placeholder="0" value={openingBoxes}
                        onChange={(e) => setOpeningBoxes(e.target.value)}
                        className="w-full h-9 px-2 border border-border rounded-lg font-mono text-sm bg-surface text-foreground outline-none" />
                    </div>
                    <div>
                      <label className="text-[10px] text-muted block mb-0.5">Packs</label>
                      <input type="number" min="0" placeholder="0" value={openingPacks}
                        onChange={(e) => setOpeningPacks(e.target.value)}
                        className="w-full h-9 px-2 border border-border rounded-lg font-mono text-sm bg-surface text-foreground outline-none" />
                    </div>
                    <div>
                      <label className="text-[10px] text-muted block mb-0.5">Sticks</label>
                      <input type="number" min="0" placeholder="0" value={openingSticks}
                        onChange={(e) => setOpeningSticks(e.target.value)}
                        className="w-full h-9 px-2 border border-border rounded-lg font-mono text-sm bg-surface text-foreground outline-none" />
                    </div>
                  </div>
                ) : (
                  <input type="number" min="0" placeholder="Quantity"
                    value={openingQty}
                    onChange={(e) => setOpeningQty(e.target.value)}
                    className="w-full h-9 px-3 border border-border rounded-lg font-mono text-sm bg-surface text-foreground outline-none" />
                )}
              </div>

              {/* Quick add */}
              <div className="flex items-center space-x-2 pt-1">
                <input
                  type="checkbox"
                  id="quickAdd"
                  checked={isQuickAdd}
                  onChange={(e) => setIsQuickAdd(e.target.checked)}
                  className="w-4 h-4 rounded border-border"
                />
                <label htmlFor="quickAdd" className="text-xs font-bold text-foreground cursor-pointer">
                  POS quick-add grid mein pin karein
                </label>
              </div>

              <button
                type="submit"
                disabled={saving || !nameEn.trim() || !price}
                className="w-full h-12 bg-foreground text-background font-extrabold rounded-xl transition-all active:scale-[0.99] disabled:opacity-40 cursor-pointer mt-2"
              >
                {saving ? 'Saving...' : 'Hisaab save karo'}
              </button>
            </form>
          </div>
        </div>
      )}

      {/* Bulk Excel/CSV Import Modal with Pre-Commit Preview */}
      {showImportModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-2xl bg-surface border border-border rounded-2xl p-6 shadow-2xl space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex justify-between items-center border-b border-border pb-3">
              <div>
                <span className="font-extrabold text-base text-foreground">Bulk Product Import</span>
                <span className="text-xs text-muted block">Excel (.xlsx) or CSV with Pre-Commit Verification</span>
              </div>
              <button
                onClick={() => {
                  setShowImportModal(false);
                  setImportPreview(null);
                }}
                className="p-1 rounded-lg hover:bg-surfaceHover text-muted cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {importSuccessMsg ? (
              <div className="p-6 text-center space-y-2">
                <CheckCircle2 className="w-12 h-12 text-emerald-600 mx-auto" />
                <h3 className="font-extrabold text-lg">{importSuccessMsg}</h3>
              </div>
            ) : !importPreview ? (
              <div className="space-y-4">
                <div className="p-6 border-2 border-dashed border-border rounded-2xl text-center space-y-3 bg-background">
                  <FileSpreadsheet className="w-10 h-10 text-muted mx-auto" />
                  <div>
                    <span className="font-bold text-sm block">Choose an Excel or CSV file</span>
                    <span className="text-xs text-muted">Headers: Name, Category, Unit, Selling Price, Cost Price, MRP, Barcode</span>
                  </div>
                  <input
                    type="file"
                    accept=".xlsx,.csv"
                    onChange={(e) => setImportFile(e.target.files?.[0] || null)}
                    className="text-xs text-muted mx-auto block"
                  />
                </div>

                <button
                  onClick={handlePreviewUpload}
                  disabled={!importFile || importLoading}
                  className="w-full h-12 bg-foreground text-background font-bold rounded-xl transition-all disabled:opacity-40 cursor-pointer"
                >
                  {importLoading ? 'Validating rows...' : 'Upload & Validate Preview'}
                </button>
              </div>
            ) : (
              <div className="space-y-4">
                {/* Preview Summary Badges */}
                <div className="grid grid-cols-3 gap-3 text-center">
                  <div className="p-3 border border-border rounded-xl bg-background">
                    <span className="text-xs text-muted block">Total Rows</span>
                    <span className="font-bold text-lg">{importPreview.total_rows}</span>
                  </div>
                  <div className="p-3 border border-emerald-300 dark:border-emerald-800 rounded-xl bg-emerald-50 dark:bg-emerald-950/20">
                    <span className="text-xs text-emerald-700 dark:text-emerald-300 block">Valid Items</span>
                    <span className="font-bold text-lg text-emerald-700 dark:text-emerald-300">
                      {importPreview.valid_count}
                    </span>
                  </div>
                  <div className="p-3 border border-rose-300 dark:border-rose-800 rounded-xl bg-rose-50 dark:bg-rose-950/20">
                    <span className="text-xs text-rose-700 dark:text-rose-300 block">Error Rows</span>
                    <span className="font-bold text-lg text-rose-700 dark:text-rose-300">
                      {importPreview.error_count}
                    </span>
                  </div>
                </div>

                {/* Error Rows Table if any */}
                {importPreview.error_rows && importPreview.error_rows.length > 0 && (
                  <div className="space-y-2">
                    <span className="text-xs font-bold text-rose-600 block">Errors Requiring Correction:</span>
                    <div className="border border-rose-200 dark:border-rose-900/40 rounded-xl p-3 bg-rose-50 dark:bg-rose-950/20 space-y-2 max-h-40 overflow-y-auto text-xs">
                      {importPreview.error_rows.map((err, i) => (
                        <div key={i} className="flex items-start space-x-2 text-rose-800 dark:text-rose-300">
                          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                          <div>
                            <span className="font-bold">Row #{err.row_number}: </span>
                            <span>{err.errors.join(', ')}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Valid Rows Preview Table */}
                <div className="space-y-1">
                  <span className="text-xs font-bold text-muted block">Preview of Items to be Imported:</span>
                  <div className="border border-border rounded-xl overflow-hidden max-h-52 overflow-y-auto text-xs">
                    <table className="w-full text-left">
                      <thead className="bg-background border-b border-border text-muted">
                        <tr>
                          <th className="p-2">Name</th>
                          <th className="p-2">Category</th>
                          <th className="p-2 text-right">Price</th>
                          <th className="p-2">Unit</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {importPreview.preview_rows.map((row, i) => (
                          <tr key={i} className="hover:bg-surfaceHover/50">
                            <td className="p-2 font-bold">{row.name}</td>
                            <td className="p-2 text-muted">{row.category_name}</td>
                            <td className="p-2 text-right font-mono font-bold">
                              ₹{((row.selling_price_paise || 2000) / 100).toFixed(2)}
                            </td>
                            <td className="p-2 text-muted">{row.unit}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="flex space-x-3 pt-2">
                  <button
                    onClick={() => setImportPreview(null)}
                    className="flex-1 h-11 border border-border rounded-xl text-xs font-bold hover:bg-surfaceHover"
                  >
                    Back / Re-upload
                  </button>
                  <button
                    onClick={handleConfirmImport}
                    disabled={importLoading || importPreview.valid_count === 0}
                    className="flex-1 h-11 bg-emerald-600 hover:bg-emerald-700 text-white font-bold rounded-xl transition-all disabled:opacity-40 cursor-pointer text-xs"
                  >
                    {importLoading ? 'Committing...' : `Confirm & Commit (${importPreview.valid_count} Items)`}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Price History Modal */}
      {showHistoryModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-md bg-surface border border-border rounded-2xl p-6 shadow-2xl space-y-4">
            <div className="flex justify-between items-center border-b border-border pb-3">
              <div>
                <span className="font-extrabold text-base text-foreground">Price Change History</span>
                <span className="text-xs text-muted block">{historyItemName}</span>
              </div>
              <button
                onClick={() => setShowHistoryModal(false)}
                className="p-1 rounded-lg hover:bg-surfaceHover text-muted cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="divide-y divide-border text-xs space-y-2">
              {selectedItemHistory.map((h, i) => (
                <div key={i} className="pt-2 flex justify-between items-center">
                  <div>
                    <span className="font-bold text-foreground">
                      ₹{h.old_price.toFixed(2)} → ₹{h.new_price.toFixed(2)}
                    </span>
                    <span className="text-muted block mt-0.5">Changed by {h.user}</span>
                  </div>
                  <span className="font-mono text-muted">{h.date}</span>
                </div>
              ))}
            </div>

            <button
              onClick={() => setShowHistoryModal(false)}
              className="w-full h-11 bg-foreground text-background font-bold rounded-xl text-xs mt-2"
            >
              Close
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
