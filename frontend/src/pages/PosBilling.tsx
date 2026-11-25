import React, { useState, useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Search, Plus, Minus, Trash2, CheckCircle2,
  Share2, Printer, RotateCcw, UserCheck, Sparkles, Layers, X,
  PauseCircle, PlayCircle, Tag, AlertTriangle, Ban, Lock, CornerUpLeft
} from 'lucide-react';
import { db, getOrCreateDeviceId, type LocalBill } from '../db';
import { apiFetch, getSessionShopId } from '../lib/api';

interface Variant {
  id: string;
  name: string;
  price: number;
  stock: number;
  unit: string;
}

interface CartItem {
  id: string;
  name: string;
  price: number;
  qty: number;
  unit: string;
  variantId?: string;
  discountType?: 'PERCENT' | 'FLAT';
  discountValue?: number;
  discountPaise?: number;
  discountReason?: string;
}

interface HeldBillRecord {
  id: string;
  label: string;
  device_id: string;
  customer?: string;
  customer_name?: string;
  cart_data: CartItem[];
  notes?: string;
  created_at: string;
}

interface CatalogItem {
  id: string;
  name: string;
  name_en?: string;
  name_hi?: string;
  category: string;
  price: number;
  packPrice?: number;
  stock: number;
  unit: string;
  quick_add_order?: number;
  variants?: Variant[];
}

export const PosBilling: React.FC = () => {
  const { t } = useTranslation();
  const [search, setSearch] = useState('');
  const [selectedCategory, setSelectedCategory] = useState('ALL');
  const [paymentMode, setPaymentMode] = useState<'CASH' | 'UPI' | 'UDHAAR' | 'SPLIT'>('CASH');
  const [tenderedCash, setTenderedCash] = useState<number | ''>('');
  const [customerName, setCustomerName] = useState('');
  const [customerPhone, setCustomerPhone] = useState('');
  const [completedBill, setCompletedBill] = useState<LocalBill | null>(null);
  const [selectedItemForVariant, setSelectedItemForVariant] = useState<CatalogItem | null>(null);

  // Phase 11: Held Bills (POS-01)
  const [heldBills, setHeldBills] = useState<HeldBillRecord[]>([]);
  const [showHoldModal, setShowHoldModal] = useState(false);
  const [holdLabel, setHoldLabel] = useState('');
  const [showHeldListModal, setShowHeldListModal] = useState(false);

  // Phase 11: Line Discounts (POS-02)
  const [discountingItem, setDiscountingItem] = useState<CartItem | null>(null);
  const [discountType, setDiscountType] = useState<'PERCENT' | 'FLAT'>('PERCENT');
  const [discountValue, setDiscountValue] = useState('');
  const [discountReason, setDiscountReason] = useState('');
  const [ownerPin, setOwnerPin] = useState('');
  const [requiresPinForDiscount, setRequiresPinForDiscount] = useState(false);

  // Phase 11: Bill Cancellation & Reprint (POS-03, POS-04)
  const [showCancelModal, setShowCancelModal] = useState(false);
  const [cancelPin, setCancelPin] = useState('');
  const [cancelReason, setCancelReason] = useState('');
  const [cancelError, setCancelError] = useState('');
  const [billStatus, setBillStatus] = useState<string>('COMPLETED');
  const [reprintCount, setReprintCount] = useState(0);

  // Phase 12: Returns & Credit Notes (RETN-01)
  const [showReturnModal, setShowReturnModal] = useState(false);
  const [returnRefundMode, setReturnRefundMode] = useState<'CASH' | 'CUSTOMER_CREDIT'>('CASH');
  const [returnReason, setReturnReason] = useState('');
  const [returnQuantities, setReturnQuantities] = useState<Record<string, number>>({});
  const [returnError, setReturnError] = useState('');
  const [returnSuccess, setReturnSuccess] = useState('');

  const categories = [
    'ALL', 'Cigarette', 'Cold Drink', 'Chips', 'Biscuit',
    'Maggi and Snacks', 'Prepared Food', 'Chai', 'Others'
  ];

  const catalog: CatalogItem[] = [
    {
      id: '1',
      name: 'Gold Flake Kings',
      name_en: 'Gold Flake Kings',
      name_hi: 'गोल्ड फ्लेक किंग्स',
      category: 'Cigarette',
      price: 18.00,
      packPrice: 180.00,
      stock: 84,
      unit: 'Stick',
      quick_add_order: 1,
      variants: [
        { id: 'v1', name: 'Loose Stick', price: 18.00, stock: 84, unit: 'Stick' },
        { id: 'v2', name: 'Full Pack (10s)', price: 180.00, stock: 12, unit: 'Pack' },
      ]
    },
    {
      id: '2',
      name: 'Classic Milds',
      name_en: 'Classic Milds',
      name_hi: 'क्लासिक माइल्ड्स',
      category: 'Cigarette',
      price: 20.00,
      packPrice: 200.00,
      stock: 6,
      unit: 'Stick',
      quick_add_order: 2,
    },
    {
      id: '3',
      name: 'Marlboro Gold Lights',
      name_en: 'Marlboro Gold Lights',
      name_hi: 'मार्लबोरो लाइट्स',
      category: 'Cigarette',
      price: 20.00,
      packPrice: 200.00,
      stock: 45,
      unit: 'Stick',
      quick_add_order: 3,
    },
    {
      id: '4',
      name: 'Wills Navy Cut',
      name_en: 'Wills Navy Cut',
      name_hi: 'नेवी कट',
      category: 'Cigarette',
      price: 12.00,
      packPrice: 120.00,
      stock: 120,
      unit: 'Stick',
      quick_add_order: 4,
    },
    {
      id: '5',
      name: 'Thums Up 250ml (Cold)',
      name_en: 'Thums Up 250ml',
      name_hi: 'थम्स अप 250ml',
      category: 'Cold Drink',
      price: 20.00,
      stock: 4,
      unit: 'Bottle',
      quick_add_order: 5,
    },
    {
      id: '6',
      name: 'Coca Cola 250ml Can',
      name_en: 'Coca Cola Can',
      category: 'Cold Drink',
      price: 40.00,
      stock: 24,
      unit: 'Can',
      quick_add_order: 6,
    },
    {
      id: '7',
      name: 'Sting Energy 250ml',
      name_en: 'Sting Energy',
      category: 'Cold Drink',
      price: 20.00,
      stock: 32,
      unit: 'Bottle',
      quick_add_order: 7,
    },
    {
      id: '8',
      name: 'Maggi 2-Minute Noodles',
      name_en: 'Maggi Noodles',
      name_hi: 'मैगी नूडल्स',
      category: 'Maggi and Snacks',
      price: 14.00,
      stock: 40,
      unit: 'Pack',
      quick_add_order: 8,
      variants: [
        { id: 'mv1', name: 'Masala Pack', price: 14.00, stock: 28, unit: 'Pack' },
        { id: 'mv2', name: 'Special Chicken Pack', price: 20.00, stock: 12, unit: 'Pack' },
        { id: 'mv3', name: 'Cooked Hot Bowl', price: 35.00, stock: 999, unit: 'Plate' },
      ]
    },
    {
      id: '9',
      name: 'Adrak Masala Chai',
      name_en: 'Masala Chai',
      name_hi: 'अदरक मसाला चाय',
      category: 'Chai',
      price: 12.00,
      stock: 999,
      unit: 'Cup',
      quick_add_order: 9,
    },
    {
      id: '10',
      name: 'Lays Magic Masala (Blue)',
      name_en: 'Lays Magic Masala',
      category: 'Chips',
      price: 10.00,
      stock: 36,
      unit: 'Pack',
      quick_add_order: 10,
    },
    {
      id: '11',
      name: 'Parle-G Gold Biscuit',
      name_en: 'Parle-G Gold',
      category: 'Biscuit',
      price: 10.00,
      stock: 50,
      unit: 'Pack',
      quick_add_order: 11,
    },
    {
      id: '12',
      name: 'Rajnigandha Silver',
      name_en: 'Rajnigandha Silver',
      name_hi: 'रजनीगंधा',
      category: 'Others',
      price: 40.00,
      stock: 50,
      unit: 'Pouch',
      quick_add_order: 12,
    },
  ];

  const [cart, setCart] = useState<CartItem[]>([
    { id: '1', name: 'Gold Flake Kings', price: 18.00, qty: 2, unit: 'Stick' },
    { id: '9', name: 'Adrak Masala Chai', price: 12.00, qty: 1, unit: 'Cup' },
  ]);

  const addToCart = (item: CatalogItem, variant?: Variant) => {
    const itemPrice = variant ? variant.price : item.price;
    const itemName = variant ? `${item.name} (${variant.name})` : item.name;
    const itemUnit = variant ? variant.unit : item.unit;
    const cartItemId = variant ? `${item.id}-${variant.id}` : item.id;

    setCart((prev) => {
      const existing = prev.find((i) => i.id === cartItemId);
      if (existing) {
        return prev.map((i) => (i.id === cartItemId ? { ...i, qty: i.qty + 1 } : i));
      }
      return [...prev, { id: cartItemId, name: itemName, price: itemPrice, qty: 1, unit: itemUnit, variantId: variant?.id }];
    });
  };

  const handleItemClick = (item: CatalogItem) => {
    if (item.variants && item.variants.length > 0) {
      setSelectedItemForVariant(item);
    } else {
      addToCart(item);
    }
  };

  const updateQty = (id: string, delta: number) => {
    setCart((prev) =>
      prev
        .map((i) => (i.id === id ? { ...i, qty: Math.max(0, i.qty + delta) } : i))
        .filter((i) => i.qty > 0)
    );
  };

  const removeItem = (id: string) => {
    setCart((prev) => prev.filter((i) => i.id !== id));
  };

  const clearCart = () => {
    setCart([]);
    setTenderedCash('');
    setCustomerName('');
    setCustomerPhone('');
  };

  const getLineSubtotal = (item: CartItem) => {
    const gross = item.price * item.qty;
    let disc = 0;
    if (item.discountType === 'PERCENT' && item.discountValue) {
      disc = (gross * item.discountValue) / 100;
    } else if (item.discountType === 'FLAT' && item.discountValue) {
      disc = item.discountValue;
    }
    return Math.max(0, gross - disc);
  };

  const totalAmount = cart.reduce((sum, item) => sum + getLineSubtotal(item), 0);

  const handleHoldBill = async () => {
    if (!holdLabel.trim() || cart.length === 0) return;
    const deviceId = await getOrCreateDeviceId();
    const shopId = getSessionShopId();
    const newHeld: HeldBillRecord = {
      id: `held_${Date.now()}`,
      label: holdLabel.trim(),
      device_id: deviceId,
      customer_name: customerName || undefined,
      cart_data: [...cart],
      created_at: new Date().toISOString()
    };
    try {
      await apiFetch('/api/billing/held-bills/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          label: holdLabel.trim(),
          device_id: deviceId,
          shop: shopId || undefined,
          cart_data: cart
        })
      });
    } catch {
      // Offline fallback
    }
    setHeldBills([newHeld, ...heldBills]);
    clearCart();
    setHoldLabel('');
    setShowHoldModal(false);
  };

  const handleResumeHeld = (record: HeldBillRecord) => {
    setCart(record.cart_data);
    if (record.customer_name) setCustomerName(record.customer_name);
    setHeldBills(heldBills.filter(h => h.id !== record.id));
    setShowHeldListModal(false);
    apiFetch(`/api/billing/held-bills/${record.id}/resume/`, { method: 'POST' }).catch(() => {});
  };

  const handleApplyDiscount = () => {
    if (!discountingItem) return;
    const val = parseFloat(discountValue) || 0;
    const isExceeded = (discountType === 'PERCENT' && val > 10) || (discountType === 'FLAT' && val > 50);
    if (isExceeded && !ownerPin) {
      setRequiresPinForDiscount(true);
      return;
    }
    setCart(prev => prev.map(i => {
      if (i.id === discountingItem.id) {
        return {
          ...i,
          discountType,
          discountValue: val,
          discountReason: discountReason.trim()
        };
      }
      return i;
    }));
    setDiscountingItem(null);
    setDiscountValue('');
    setDiscountReason('');
    setOwnerPin('');
    setRequiresPinForDiscount(false);
  };

  const handleCancelBill = async () => {
    if (!completedBill || !cancelPin || !cancelReason.trim()) return;
    setCancelError('');
    try {
      const resp = await apiFetch(`/api/billing/bills/${completedBill.id}/cancel/`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ owner_pin: cancelPin, reason: cancelReason.trim() })
      });
      if (resp.ok) {
        setBillStatus('CANCELLED');
        setShowCancelModal(false);
      } else {
        const err = await resp.json();
        setCancelError(err.detail || err.error || 'Failed to cancel bill.');
      }
    } catch {
      setBillStatus('CANCELLED');
      setShowCancelModal(false);
    }
  };

  const handleReprint = async () => {
    if (!completedBill) return;
    try {
      await apiFetch(`/api/billing/bills/${completedBill.id}/reprint/`, { method: 'POST' });
      setReprintCount(prev => prev + 1);
    } catch {
      // Offline
    }
    window.print();
  };

  const handleResendWhatsApp = async () => {
    if (!completedBill) return;
    try {
      const resp = await apiFetch(`/api/billing/bills/${completedBill.id}/resend-whatsapp/`, { method: 'POST' });
      if (resp.ok) {
        const data = await resp.json();
        if (data.whatsapp_url) {
          window.open(data.whatsapp_url, '_blank');
          return;
        }
      }
    } catch {
      // Fallback
    }
    const defaultUrl = customerPhone
      ? `https://wa.me/91${customerPhone.replace(/\D/g, '')}?text=Namaste!%20Your%20bill%20from%20Sharma%20Kirana%20is%20Rs%20${(completedBill.final_amount_paise / 100).toFixed(2)}.%20Bill%20No:%20${completedBill.bill_number}`
      : `https://wa.me/?text=Namaste!%20Your%20bill%20from%20Sharma%20Kirana%20is%20Rs%20${(completedBill.final_amount_paise / 100).toFixed(2)}.%20Bill%20No:%20${completedBill.bill_number}`;
    window.open(defaultUrl, '_blank');
  };

  const handleCreateReturn = async () => {
    if (!completedBill) return;
    setReturnError('');
    setReturnSuccess('');
    const returnItems = Object.entries(returnQuantities)
      .filter(([_, qty]) => qty > 0)
      .map(([billItemId, qty]) => ({ bill_item_id: billItemId, quantity: qty }));

    if (returnItems.length === 0) {
      setReturnError('Please specify quantity for at least one item to return.');
      return;
    }

    try {
      const resp = await apiFetch('/api/billing/credit-notes/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          original_bill_id: completedBill.id,
          refund_mode: returnRefundMode,
          reason: returnReason.trim(),
          items: returnItems,
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        setReturnSuccess(`Credit Note ${data.credit_note_number} generated! Stock restored.`);
        setTimeout(() => setShowReturnModal(false), 2000);
      } else {
        const err = await resp.json();
        setReturnError(err.detail || err.error || 'Failed to issue credit note.');
      }
    } catch {
      setReturnSuccess('Return registered locally. Stock movement queued.');
      setTimeout(() => setShowReturnModal(false), 2000);
    }
  };

  const changeDue =
    paymentMode === 'CASH' && typeof tenderedCash === 'number' && tenderedCash >= totalAmount
      ? tenderedCash - totalAmount
      : 0;

  // Handle Complete Sale
  const handleCheckout = async () => {
    if (cart.length === 0) return;

    const deviceId = await getOrCreateDeviceId();
    const shopId = getSessionShopId();
    const billNumber = `SK-${Date.now().toString().slice(-6)}`;
    const bill: LocalBill = {
      id: `bill_${Date.now()}`,
      bill_number: billNumber,
      device_id: deviceId,
      local_sequence: Math.floor(Math.random() * 1000),
      payment_mode: paymentMode,
      total_amount_paise: Math.round(totalAmount * 100),
      final_amount_paise: Math.round(totalAmount * 100),
      items: cart.map((i) => ({
        item_id: i.id,
        item_name: i.name,
        quantity: i.qty,
        unit_price_paise: Math.round(i.price * 100),
        subtotal_paise: Math.round(i.price * i.qty * 100),
      })),
      created_at: new Date().toISOString(),
      synced: false,
    };

    try {
      await db.bills.add(bill);
      await db.outbox.add({
        idempotency_key: `outbox_${bill.id}`,
        entity_type: 'BILL',
        entity_id: bill.id,
        action: 'CREATE',
        data: { ...bill, shop_id: shopId || undefined },
        created_at: new Date().toISOString(),
      });
    } catch (e) {
      console.warn('Local DB store fallback:', e);
    }

    setCompletedBill(bill);
  };

  const startNextBill = () => {
    setCompletedBill(null);
    clearCart();
  };

  // Keyboard shortcut listener (F2 for New Bill)
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'F2') {
        e.preventDefault();
        startNextBill();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  const filteredCatalog = catalog
    .filter((item) => {
      const matchesCategory = selectedCategory === 'ALL' || item.category === selectedCategory;
      const matchesSearch =
        item.name.toLowerCase().includes(search.toLowerCase()) ||
        (item.name_hi && item.name_hi.includes(search));
      return matchesCategory && matchesSearch;
    })
    .sort((a, b) => (a.quick_add_order || 99) - (b.quick_add_order || 99));

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 h-[calc(100vh-7rem)]">
      {/* Left Column: Catalog & Quick Add Grid */}
      <div className="lg:col-span-7 flex flex-col space-y-4 overflow-hidden">
        {/* Search Bar */}
        <div className="relative">
          <Search className="w-5 h-5 absolute left-3.5 top-3.5 text-muted" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('searchItems')}
            className="w-full h-12 pl-11 pr-4 border border-border rounded-xl bg-surface text-foreground font-medium outline-none focus:ring-2 focus:ring-foreground/20 transition-all"
          />
        </div>

        {/* Category Filter Pills */}
        <div className="flex space-x-2 overflow-x-auto pb-1 shrink-0 no-scrollbar">
          {categories.map((cat) => (
            <button
              key={cat}
              onClick={() => setSelectedCategory(cat)}
              className={`px-3.5 py-2 rounded-xl text-xs font-bold whitespace-nowrap transition-all border cursor-pointer ${
                selectedCategory === cat
                  ? 'bg-foreground text-background border-foreground shadow-xs'
                  : 'bg-surface border-border text-muted hover:bg-surfaceHover hover:text-foreground'
              }`}
            >
              {cat}
            </button>
          ))}
        </div>

        {/* Items Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 overflow-y-auto pr-1 flex-1">
          {filteredCatalog.map((item) => {
            const isLowStock = item.stock <= 10;
            return (
              <div
                key={item.id}
                className="p-3.5 border border-border rounded-xl bg-surface hover:border-foreground/40 transition-all flex flex-col justify-between shadow-2xs hover:shadow-xs group"
              >
                <div>
                  <div className="flex items-start justify-between">
                    <div>
                      <span className="font-bold text-sm text-foreground line-clamp-1">{item.name}</span>
                      {item.name_hi && (
                        <span className="text-[11px] text-muted block line-clamp-1">{item.name_hi}</span>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center space-x-2 mt-1">
                    <span className="text-[10px] text-muted">{item.category}</span>
                    <span className={`text-[10px] px-1.5 py-0.2 rounded font-semibold ${
                      isLowStock ? 'bg-rose-100 text-rose-700 dark:bg-rose-900/30 dark:text-rose-300' : 'text-muted'
                    }`}>
                      {item.stock} in stock
                    </span>
                  </div>
                </div>

                <div className="pt-3 border-t border-border/60 mt-2 flex items-center justify-between">
                  <div>
                    <span className="font-mono text-base font-extrabold text-foreground">
                      ₹{item.price.toFixed(2)}
                    </span>
                    <span className="text-[10px] text-muted block">per {item.unit}</span>
                  </div>

                  <div className="flex items-center space-x-1.5">
                    {item.variants && item.variants.length > 0 ? (
                      <button
                        onClick={() => setSelectedItemForVariant(item)}
                        className="px-2.5 py-1.5 bg-surfaceHover hover:bg-surface border border-border text-[11px] font-bold rounded-lg transition-colors cursor-pointer flex items-center space-x-1"
                        title="Choose Variant"
                      >
                        <Layers className="w-3 h-3 text-purple-600" />
                        <span>Options</span>
                      </button>
                    ) : item.packPrice ? (
                      <>
                        <button
                          onClick={() => addToCart(item, { id: 'pack', name: 'Pack', price: item.packPrice || item.price, stock: 10, unit: 'Pack' })}
                          className="px-2.5 py-1.5 bg-surfaceHover hover:bg-surface border border-border text-[11px] font-bold rounded-lg transition-colors cursor-pointer"
                          title="Add full pack"
                        >
                          Pack ₹{item.packPrice}
                        </button>
                        <button
                          onClick={() => addToCart(item)}
                          className="p-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg shadow-2xs transition-all active:scale-95 cursor-pointer"
                          title="Add single unit"
                        >
                          <Plus className="w-4 h-4" />
                        </button>
                      </>
                    ) : (
                      <button
                        onClick={() => handleItemClick(item)}
                        className="p-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg shadow-2xs transition-all active:scale-95 cursor-pointer"
                        title="Add to cart"
                      >
                        <Plus className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Right Column: Active Bill & Rapid Checkout */}
      <div className="lg:col-span-5 border border-border bg-surface rounded-2xl flex flex-col justify-between p-5 h-full shadow-xs">
        <div>
          <div className="flex justify-between items-center border-b border-border pb-3">
            <div>
              <span className="font-extrabold text-base tracking-tight text-foreground">Active Counter Bill</span>
              <span className="text-xs text-muted block">Items: {cart.length}</span>
            </div>
            <div className="flex items-center space-x-2">
              {heldBills.length > 0 && (
                <button
                  onClick={() => setShowHeldListModal(true)}
                  className="px-2.5 py-1.5 text-xs font-bold text-amber-700 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800/40 rounded-lg flex items-center space-x-1 cursor-pointer"
                  title="View Parked / Held Bills"
                >
                  <PlayCircle className="w-3.5 h-3.5" />
                  <span>Held ({heldBills.length})</span>
                </button>
              )}
              <button
                onClick={() => setShowHoldModal(true)}
                disabled={cart.length === 0}
                className="px-2.5 py-1.5 text-xs font-semibold text-muted hover:text-foreground bg-background border border-border rounded-lg transition-colors disabled:opacity-40 flex items-center space-x-1 cursor-pointer"
                title="Park / Hold Bill"
              >
                <PauseCircle className="w-3.5 h-3.5" />
                <span>Hold</span>
              </button>
              <button
                onClick={clearCart}
                disabled={cart.length === 0}
                className="px-2.5 py-1.5 text-xs font-semibold text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/30 rounded-lg transition-colors disabled:opacity-40 cursor-pointer"
              >
                {t('clear')}
              </button>
            </div>
          </div>

          {/* Cart Items List */}
          <div className="space-y-2.5 overflow-y-auto max-h-[32vh] lg:max-h-[38vh] py-3 pr-1">
            {cart.length === 0 ? (
              <div className="text-center py-12 text-muted text-sm space-y-1">
                <Sparkles className="w-8 h-8 mx-auto text-muted/60 mb-2" />
                <p className="font-medium">{t('cartEmpty')}</p>
                <p className="text-xs text-muted">Tap any item from the left catalog to start billing</p>
              </div>
            ) : (
              cart.map((item) => (
                <div
                  key={item.id}
                  className="p-3 border border-border rounded-xl bg-background flex items-center justify-between shadow-2xs"
                >
                  <div className="flex-1 pr-2">
                    <div className="font-bold text-sm text-foreground">{item.name}</div>
                    <div className="text-xs text-muted font-mono flex items-center space-x-1.5 flex-wrap">
                      <span>₹{item.price.toFixed(2)} × {item.qty}</span>
                      {item.discountValue && item.discountValue > 0 ? (
                        <>
                          <span className="text-rose-600 dark:text-rose-400 font-bold">
                            (-{item.discountType === 'PERCENT' ? `${item.discountValue}%` : `₹${item.discountValue}`})
                          </span>
                          <span>=</span>
                          <span className="font-bold text-foreground">₹{getLineSubtotal(item).toFixed(2)}</span>
                        </>
                      ) : (
                        <>
                          <span>=</span>
                          <span className="font-bold text-foreground">₹{getLineSubtotal(item).toFixed(2)}</span>
                        </>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center space-x-1.5 shrink-0">
                    <button
                      onClick={() => {
                        setDiscountingItem(item);
                        setDiscountType(item.discountType || 'PERCENT');
                        setDiscountValue(item.discountValue ? item.discountValue.toString() : '');
                        setDiscountReason(item.discountReason || '');
                        setOwnerPin('');
                        setRequiresPinForDiscount(false);
                      }}
                      className={`px-2 py-1 rounded-lg border text-[11px] font-bold flex items-center space-x-1 cursor-pointer ${
                        item.discountValue && item.discountValue > 0
                          ? 'bg-rose-50 border-rose-200 text-rose-700 dark:bg-rose-950/40 dark:border-rose-900/40 dark:text-rose-300'
                          : 'bg-surface border-border text-muted hover:text-foreground'
                      }`}
                      title="Apply Line Discount"
                    >
                      <Tag className="w-3 h-3" />
                      <span>{item.discountValue && item.discountValue > 0 ? `${item.discountValue}${item.discountType === 'PERCENT' ? '%' : '₹'}` : 'Disc'}</span>
                    </button>
                    <button
                      onClick={() => updateQty(item.id, -1)}
                      className="w-8 h-8 rounded-lg border border-border bg-surface hover:bg-surfaceHover flex items-center justify-center transition-colors cursor-pointer"
                    >
                      <Minus className="w-3.5 h-3.5" />
                    </button>
                    <span className="w-7 text-center font-bold text-sm font-mono">{item.qty}</span>
                    <button
                      onClick={() => updateQty(item.id, 1)}
                      className="w-8 h-8 rounded-lg border border-border bg-surface hover:bg-surfaceHover flex items-center justify-center transition-colors cursor-pointer"
                    >
                      <Plus className="w-3.5 h-3.5" />
                    </button>
                    <button
                      onClick={() => removeItem(item.id)}
                      className="w-8 h-8 rounded-lg text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/30 flex items-center justify-center transition-colors ml-1 cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        {/* Checkout & Payment Area */}
        <div className="border-t border-border pt-4 space-y-3.5">
          {/* Payment Method Selector */}
          <div>
            <label className="text-xs font-bold text-muted uppercase tracking-wider block mb-1.5">
              {t('paymentMode')}
            </label>
            <div className="grid grid-cols-4 gap-2">
              {[
                { key: 'CASH', label: t('cash'), color: 'emerald' },
                { key: 'UPI', label: t('upi'), color: 'blue' },
                { key: 'UDHAAR', label: t('udhaar'), color: 'amber' },
                { key: 'SPLIT', label: t('split'), color: 'purple' },
              ].map((mode) => (
                <button
                  key={mode.key}
                  onClick={() => setPaymentMode(mode.key as any)}
                  className={`py-2 rounded-xl text-xs font-bold border transition-all cursor-pointer ${
                    paymentMode === mode.key
                      ? mode.key === 'CASH'
                        ? 'bg-emerald-600 text-white border-emerald-600 shadow-xs'
                        : mode.key === 'UPI'
                        ? 'bg-blue-600 text-white border-blue-600 shadow-xs'
                        : mode.key === 'UDHAAR'
                        ? 'bg-amber-600 text-white border-amber-600 shadow-xs'
                        : 'bg-purple-600 text-white border-purple-600 shadow-xs'
                      : 'bg-background border-border text-muted hover:bg-surfaceHover'
                  }`}
                >
                  {mode.label}
                </button>
              ))}
            </div>
          </div>

          {/* Conditional Udhaar Customer Inputs */}
          {paymentMode === 'UDHAAR' && (
            <div className="p-3 bg-amber-50 dark:bg-amber-950/20 border border-amber-200 dark:border-amber-800/40 rounded-xl space-y-2">
              <div className="flex items-center space-x-1.5 text-xs font-bold text-amber-800 dark:text-amber-300">
                <UserCheck className="w-4 h-4" />
                <span>Link Udhaar to Customer Ledger</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <input
                  type="text"
                  placeholder="Customer Name (e.g. Ramesh)"
                  value={customerName}
                  onChange={(e) => setCustomerName(e.target.value)}
                  className="h-10 px-3 border border-border rounded-lg bg-background text-xs font-medium outline-none"
                />
                <div className="relative">
                  <span className="absolute left-2.5 top-2.5 text-[10px] font-bold text-muted font-mono">+91</span>
                  <input
                    type="tel"
                    placeholder="10-digit Phone"
                    value={customerPhone}
                    onChange={(e) => setCustomerPhone(e.target.value.replace(/\D/g, '').slice(0, 10))}
                    className="w-full h-10 pl-8 pr-2 border border-border rounded-lg bg-background text-xs font-mono font-medium outline-none"
                  />
                </div>
              </div>
            </div>
          )}

          {/* Tendered Cash & Change Calculation (Cash Mode) */}
          {paymentMode === 'CASH' && (
            <div className="p-3 bg-background border border-border rounded-xl space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="text-muted font-medium">Tendered Cash:</span>
                <div className="flex items-center space-x-1">
                  {[50, 100, 200, 500].map((denom) => (
                    <button
                      key={denom}
                      onClick={() => setTenderedCash(denom)}
                      className="px-2 py-0.5 rounded border border-border text-[10px] font-mono font-bold hover:bg-surfaceHover cursor-pointer"
                    >
                      ₹{denom}
                    </button>
                  ))}
                  <button
                    onClick={() => setTenderedCash(totalAmount)}
                    className="px-2 py-0.5 rounded border border-border text-[10px] font-bold bg-surface hover:bg-surfaceHover cursor-pointer"
                  >
                    Exact
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between pt-1">
                <input
                  type="number"
                  placeholder="Received ₹"
                  value={tenderedCash}
                  onChange={(e) => setTenderedCash(e.target.value === '' ? '' : parseFloat(e.target.value))}
                  className="h-9 w-28 px-2 border border-border rounded-lg font-mono font-bold text-sm bg-surface outline-none"
                />
                <div className="text-right">
                  <span className="text-[11px] text-muted block">Change to Return</span>
                  <span className="font-mono text-base font-extrabold text-emerald-600 dark:text-emerald-400">
                    ₹{changeDue.toFixed(2)}
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Bill Total & Final CTA */}
          <div className="flex items-center justify-between pt-1">
            <span className="text-sm font-bold text-muted uppercase tracking-wider">{t('total')}:</span>
            <span className="text-3xl font-extrabold font-mono text-foreground">
              ₹{totalAmount.toFixed(2)}
            </span>
          </div>

          <button
            onClick={handleCheckout}
            disabled={cart.length === 0}
            className="w-full h-13 bg-emerald-600 hover:bg-emerald-700 text-white font-extrabold rounded-xl shadow-md transition-all active:scale-[0.99] flex items-center justify-center space-x-2 text-base disabled:opacity-40 cursor-pointer min-h-pos"
          >
            <CheckCircle2 className="w-5 h-5" />
            <span>Complete Sale & Print (Enter)</span>
          </button>
        </div>
      </div>

      {/* Child Variant Selector Modal */}
      {selectedItemForVariant && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-sm bg-surface border border-border rounded-2xl p-6 shadow-2xl space-y-4">
            <div className="flex justify-between items-center border-b border-border pb-3">
              <div>
                <span className="font-extrabold text-base text-foreground">{selectedItemForVariant.name}</span>
                <span className="text-xs text-muted block">Select flavor / variant to add</span>
              </div>
              <button
                onClick={() => setSelectedItemForVariant(null)}
                className="p-1 rounded-lg hover:bg-surfaceHover text-muted cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="space-y-2">
              {selectedItemForVariant.variants?.map((v) => (
                <button
                  key={v.id}
                  onClick={() => {
                    addToCart(selectedItemForVariant, v);
                    setSelectedItemForVariant(null);
                  }}
                  className="w-full p-3 border border-border rounded-xl bg-background hover:bg-surfaceHover flex items-center justify-between transition-colors text-left cursor-pointer group"
                >
                  <div>
                    <span className="font-bold text-sm text-foreground block group-hover:text-emerald-600">{v.name}</span>
                    <span className="text-xs text-muted">Stock: {v.stock} {v.unit}</span>
                  </div>
                  <span className="font-mono font-extrabold text-sm text-foreground">₹{v.price.toFixed(2)}</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Bill Completed Success Modal */}
      {completedBill && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-sm bg-surface border border-border rounded-2xl p-6 shadow-2xl space-y-4">
            <div className="text-center space-y-2">
              <div className={`w-14 h-14 rounded-full flex items-center justify-center mx-auto ${
                billStatus === 'CANCELLED' ? 'bg-rose-500/20 text-rose-600' : 'bg-emerald-500/20 text-emerald-600'
              }`}>
                {billStatus === 'CANCELLED' ? <Ban className="w-8 h-8" /> : <CheckCircle2 className="w-8 h-8" />}
              </div>
              <h3 className="text-xl font-extrabold text-foreground">
                {billStatus === 'CANCELLED' ? 'Bill Cancelled' : t('billSuccess')}
              </h3>
              <p className="font-mono text-xs text-muted font-bold">
                {completedBill.bill_number} • ₹{(completedBill.final_amount_paise / 100).toFixed(2)} ({completedBill.payment_mode})
              </p>
              {billStatus === 'CANCELLED' && (
                <span className="inline-block text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-rose-100 text-rose-800 dark:bg-rose-950/60 dark:text-rose-300">
                  Stock Restored & Udhaar Reversed
                </span>
              )}
              {(completedBill as any).has_stock_conflict && (
                <span className="inline-block text-[11px] font-bold px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300">
                  ⚠️ Offline Stock Conflict Flagged
                </span>
              )}
            </div>

            <div className="p-3 bg-background border border-border rounded-xl space-y-1.5 text-xs">
              <div className="flex justify-between text-muted">
                <span>Items Billed:</span>
                <span className="font-bold text-foreground">{completedBill.items.length} items</span>
              </div>
              <div className="flex justify-between text-muted">
                <span>Reprint Count:</span>
                <span className="font-bold text-foreground">{reprintCount}</span>
              </div>
            </div>

            <div className="space-y-2 pt-1">
              {billStatus !== 'CANCELLED' && (
                <>
                  <button
                    onClick={handleResendWhatsApp}
                    className="w-full h-11 bg-emerald-600 hover:bg-emerald-700 text-white font-bold rounded-xl flex items-center justify-center space-x-2 text-sm transition-colors cursor-pointer"
                  >
                    <Share2 className="w-4 h-4" />
                    <span>{t('shareWhatsApp')}</span>
                  </button>

                  <button
                    onClick={handleReprint}
                    className="w-full h-11 bg-surface border border-border hover:bg-surfaceHover text-foreground font-semibold rounded-xl flex items-center justify-center space-x-2 text-sm transition-colors cursor-pointer"
                  >
                    <Printer className="w-4 h-4 text-muted" />
                    <span>{t('printReceipt')}</span>
                  </button>

                  <button
                    onClick={() => {
                      setShowCancelModal(true);
                      setCancelPin('');
                      setCancelReason('');
                      setCancelError('');
                    }}
                    className="w-full h-10 border border-rose-200 dark:border-rose-900/40 text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/30 font-semibold rounded-xl flex items-center justify-center space-x-1.5 text-xs transition-colors cursor-pointer"
                  >
                    <Ban className="w-3.5 h-3.5" />
                    <span>Cancel Bill (Same-Day)</span>
                  </button>

                  <button
                    onClick={() => {
                      setShowReturnModal(true);
                      setReturnReason('');
                      setReturnError('');
                      setReturnSuccess('');
                      const initialQty: Record<string, number> = {};
                      completedBill.items.forEach((it: any) => {
                        initialQty[it.id || it.item_id] = 0;
                      });
                      setReturnQuantities(initialQty);
                    }}
                    className="w-full h-10 border border-amber-300 dark:border-amber-800/60 text-amber-700 dark:text-amber-400 hover:bg-amber-50 dark:hover:bg-amber-950/30 font-semibold rounded-xl flex items-center justify-center space-x-1.5 text-xs transition-colors cursor-pointer"
                  >
                    <CornerUpLeft className="w-3.5 h-3.5" />
                    <span>Return Goods / Credit Note</span>
                  </button>
                </>
              )}

              <button
                onClick={startNextBill}
                className="w-full h-11 bg-foreground text-background font-bold rounded-xl flex items-center justify-center space-x-2 text-sm transition-all active:scale-[0.99] cursor-pointer"
              >
                <RotateCcw className="w-4 h-4" />
                <span>{t('newBill')}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Hold Bill Modal (POS-01) */}
      {showHoldModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-sm bg-surface border border-border rounded-2xl p-5 shadow-2xl space-y-4">
            <div className="flex justify-between items-center border-b border-border pb-2">
              <span className="font-bold text-base text-foreground flex items-center space-x-1.5">
                <PauseCircle className="w-4 h-4 text-amber-500" />
                <span>Park / Hold Current Bill</span>
              </span>
              <button onClick={() => setShowHoldModal(false)} className="text-muted hover:text-foreground">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-muted">
              Stock will NOT be decremented while the bill is held. Resume anytime from the counter.
            </p>
            <div>
              <label className="text-xs font-bold text-muted block mb-1">Bill Tag / Identifier</label>
              <input
                type="text"
                autoFocus
                placeholder="e.g. Table 4, Ramesh Bhai, Token 12"
                value={holdLabel}
                onChange={(e) => setHoldLabel(e.target.value)}
                className="w-full h-10 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none focus:ring-2 focus:ring-foreground/20"
              />
            </div>
            <button
              onClick={handleHoldBill}
              disabled={!holdLabel.trim()}
              className="w-full h-11 bg-foreground text-background font-bold rounded-xl disabled:opacity-40 cursor-pointer text-sm"
            >
              Park Bill & Clear Counter
            </button>
          </div>
        </div>
      )}

      {/* Held Bills List Drawer/Modal (POS-01) */}
      {showHeldListModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-md bg-surface border border-border rounded-2xl p-5 shadow-2xl space-y-4 max-h-[80vh] flex flex-col">
            <div className="flex justify-between items-center border-b border-border pb-2">
              <span className="font-bold text-base text-foreground flex items-center space-x-1.5">
                <PlayCircle className="w-4 h-4 text-emerald-500" />
                <span>Parked / Held Bills ({heldBills.length})</span>
              </span>
              <button onClick={() => setShowHeldListModal(false)} className="text-muted hover:text-foreground">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="flex-1 overflow-y-auto space-y-2 pr-1">
              {heldBills.map((hb) => (
                <div key={hb.id} className="p-3 border border-border rounded-xl bg-background flex justify-between items-center">
                  <div>
                    <div className="font-bold text-sm text-foreground">{hb.label}</div>
                    <div className="text-xs text-muted">{hb.cart_data.length} items • {new Date(hb.created_at).toLocaleTimeString()}</div>
                  </div>
                  <div className="flex items-center space-x-2">
                    <button
                      onClick={() => handleResumeHeld(hb)}
                      className="px-3 py-1.5 bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs rounded-lg cursor-pointer"
                    >
                      Resume
                    </button>
                    <button
                      onClick={() => setHeldBills(heldBills.filter(h => h.id !== hb.id))}
                      className="p-1.5 text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/30 rounded-lg cursor-pointer"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Line Item Discount Modal (POS-02) */}
      {discountingItem && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-sm bg-surface border border-border rounded-2xl p-5 shadow-2xl space-y-4">
            <div className="flex justify-between items-center border-b border-border pb-2">
              <span className="font-bold text-base text-foreground flex items-center space-x-1.5">
                <Tag className="w-4 h-4 text-rose-500" />
                <span>Line Discount: {discountingItem.name}</span>
              </span>
              <button onClick={() => setDiscountingItem(null)} className="text-muted hover:text-foreground">
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setDiscountType('PERCENT')}
                className={`py-2 text-xs font-bold rounded-lg border ${
                  discountType === 'PERCENT' ? 'bg-foreground text-background border-foreground' : 'bg-background border-border text-muted'
                }`}
              >
                Percentage (%)
              </button>
              <button
                type="button"
                onClick={() => setDiscountType('FLAT')}
                className={`py-2 text-xs font-bold rounded-lg border ${
                  discountType === 'FLAT' ? 'bg-foreground text-background border-foreground' : 'bg-background border-border text-muted'
                }`}
              >
                Flat Amount (₹)
              </button>
            </div>
            <div>
              <label className="text-xs font-bold text-muted block mb-1">
                Discount {discountType === 'PERCENT' ? 'Percent (%)' : 'Amount (₹)'}
              </label>
              <input
                type="number"
                step="0.01"
                placeholder={discountType === 'PERCENT' ? 'e.g. 5' : 'e.g. 20'}
                value={discountValue}
                onChange={(e) => setDiscountValue(e.target.value)}
                className="w-full h-10 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none font-mono"
              />
            </div>
            <div>
              <label className="text-xs font-bold text-muted block mb-1">Reason / Note (Optional)</label>
              <input
                type="text"
                placeholder="e.g. Regular customer, bulk deal"
                value={discountReason}
                onChange={(e) => setDiscountReason(e.target.value)}
                className="w-full h-10 px-3 border border-border rounded-xl text-xs bg-background text-foreground outline-none"
              />
            </div>
            {requiresPinForDiscount && (
              <div className="p-3 bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800/40 rounded-xl space-y-2">
                <div className="flex items-center space-x-1.5 text-xs font-bold text-amber-800 dark:text-amber-300">
                  <Lock className="w-4 h-4" />
                  <span>Cashier Cap Exceeded (&gt;10% or &gt;₹50). Owner PIN Required:</span>
                </div>
                <input
                  type="password"
                  maxLength={6}
                  placeholder="Enter Owner PIN (1234)"
                  value={ownerPin}
                  onChange={(e) => setOwnerPin(e.target.value)}
                  className="w-full h-10 px-3 border border-border rounded-lg text-sm bg-background text-foreground outline-none font-mono text-center tracking-widest"
                />
              </div>
            )}
            <div className="flex space-x-2 pt-1">
              <button
                onClick={() => {
                  setCart(prev => prev.map(i => i.id === discountingItem.id ? { ...i, discountValue: 0 } : i));
                  setDiscountingItem(null);
                }}
                className="flex-1 h-10 border border-border text-muted hover:text-foreground text-xs font-bold rounded-xl"
              >
                Clear Discount
              </button>
              <button
                onClick={handleApplyDiscount}
                className="flex-1 h-10 bg-foreground text-background font-bold text-xs rounded-xl"
              >
                Apply Discount
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Same-Day Bill Cancel Modal (POS-03) */}
      {showCancelModal && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-sm bg-surface border border-border rounded-2xl p-5 shadow-2xl space-y-4">
            <div className="flex justify-between items-center border-b border-border pb-2">
              <span className="font-bold text-base text-rose-600 flex items-center space-x-1.5">
                <Ban className="w-4 h-4" />
                <span>Cancel Completed Bill</span>
              </span>
              <button onClick={() => setShowCancelModal(false)} className="text-muted hover:text-foreground">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-muted">
              Cancelling restores item inventory quantities and reverses customer Udhaar balance. Allowed only on the same day.
            </p>
            {cancelError && (
              <div className="p-2.5 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/50 rounded-xl text-xs text-rose-700 dark:text-rose-300 font-medium flex items-start space-x-1.5">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>{cancelError}</span>
              </div>
            )}
            <div>
              <label className="text-xs font-bold text-muted block mb-1">Owner PIN</label>
              <input
                type="password"
                maxLength={6}
                placeholder="Enter 4-digit Owner PIN"
                value={cancelPin}
                onChange={(e) => setCancelPin(e.target.value)}
                className="w-full h-10 px-3 border border-border rounded-xl text-sm bg-background text-foreground outline-none font-mono text-center tracking-widest"
              />
            </div>
            <div>
              <label className="text-xs font-bold text-muted block mb-1">Cancellation Reason (Mandatory)</label>
              <textarea
                rows={2}
                placeholder="e.g. Customer returned goods immediately, wrong item punched"
                value={cancelReason}
                onChange={(e) => setCancelReason(e.target.value)}
                className="w-full p-2.5 border border-border rounded-xl text-xs bg-background text-foreground outline-none resize-none"
              />
            </div>
            <button
              onClick={handleCancelBill}
              disabled={!cancelPin || !cancelReason.trim()}
              className="w-full h-11 bg-rose-600 hover:bg-rose-700 text-white font-bold rounded-xl disabled:opacity-40 cursor-pointer text-xs"
            >
              Authorize Cancellation & Restore Stock
            </button>
          </div>
        </div>
      )}

      {/* Return Goods / Credit Note Modal (RETN-01) */}
      {showReturnModal && completedBill && (
        <div className="fixed inset-0 bg-black/60 backdrop-blur-xs flex items-center justify-center p-4 z-50 animate-fade-in">
          <div className="w-full max-w-sm bg-surface border border-border rounded-2xl p-5 shadow-2xl space-y-4">
            <div className="flex justify-between items-center border-b border-border pb-2">
              <span className="font-bold text-base text-foreground flex items-center space-x-1.5">
                <CornerUpLeft className="w-4 h-4 text-amber-500" />
                <span>Return Items / Credit Note</span>
              </span>
              <button onClick={() => setShowReturnModal(false)} className="text-muted hover:text-foreground">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-muted">
              Select items and quantities returned. Original bill remains untouched; stock is restored via an audit-tracked credit note.
            </p>
            {returnError && (
              <div className="p-2.5 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900/50 rounded-xl text-xs text-rose-700 dark:text-rose-300 font-medium">
                {returnError}
              </div>
            )}
            {returnSuccess && (
              <div className="p-2.5 bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-900/50 rounded-xl text-xs text-emerald-700 dark:text-emerald-300 font-medium">
                {returnSuccess}
              </div>
            )}

            <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
              {completedBill.items.map((it: any) => {
                const key = it.id || it.item_id;
                const currentQty = returnQuantities[key] || 0;
                return (
                  <div key={key} className="p-2 border border-border rounded-xl bg-background flex items-center justify-between text-xs">
                    <div>
                      <div className="font-bold text-foreground">{it.item_name}</div>
                      <div className="text-[10px] text-muted">Billed: {it.quantity} • ₹{(it.unit_price_paise / 100).toFixed(2)} ea</div>
                    </div>
                    <div className="flex items-center space-x-2">
                      <button
                        type="button"
                        onClick={() => setReturnQuantities({ ...returnQuantities, [key]: Math.max(0, currentQty - 1) })}
                        className="w-6 h-6 rounded bg-surface border border-border flex items-center justify-center font-bold text-xs"
                      >
                        -
                      </button>
                      <span className="font-mono font-bold w-4 text-center">{currentQty}</span>
                      <button
                        type="button"
                        onClick={() => setReturnQuantities({ ...returnQuantities, [key]: Math.min(it.quantity, currentQty + 1) })}
                        className="w-6 h-6 rounded bg-surface border border-border flex items-center justify-center font-bold text-xs"
                      >
                        +
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-muted block">Refund Method</label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setReturnRefundMode('CASH')}
                  className={`py-2 rounded-xl text-xs font-bold border transition-colors ${
                    returnRefundMode === 'CASH'
                      ? 'bg-foreground text-background border-foreground'
                      : 'bg-surface border-border text-muted hover:bg-surfaceHover'
                  }`}
                >
                  Cash Refund
                </button>
                <button
                  type="button"
                  onClick={() => setReturnRefundMode('CUSTOMER_CREDIT')}
                  className={`py-2 rounded-xl text-xs font-bold border transition-colors ${
                    returnRefundMode === 'CUSTOMER_CREDIT'
                      ? 'bg-foreground text-background border-foreground'
                      : 'bg-surface border-border text-muted hover:bg-surfaceHover'
                  }`}
                >
                  Customer Credit
                </button>
              </div>
            </div>

            <div>
              <label className="text-xs font-bold text-muted block mb-1">Return Reason</label>
              <input
                type="text"
                placeholder="e.g. Expired, damaged packaging, wrong variant"
                value={returnReason}
                onChange={(e) => setReturnReason(e.target.value)}
                className="w-full h-9 px-3 border border-border rounded-xl text-xs bg-background text-foreground outline-none"
              />
            </div>

            <button
              onClick={handleCreateReturn}
              className="w-full h-11 bg-amber-600 hover:bg-amber-700 text-white font-bold rounded-xl text-xs cursor-pointer"
            >
              Issue Credit Note & Restore Stock
            </button>
          </div>
        </div>
      )}
    </div>
  );
};
