import React from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

export const Dashboard: React.FC = () => {
  const { t } = useTranslation();

  const metrics = [
    { label: t('todaySales'), value: '₹6,480.00', hint: '18 bills' },
    { label: t('cashInDrawer'), value: '₹4,120.00', hint: t('cashBalanced') },
    { label: t('totalUdhaar'), value: '₹12,850.00', hint: t('customersPending', { count: 16 }) },
    { label: t('lowStockCount'), value: '3 items', hint: 'Gold Flake, Thums Up' },
  ];

  const recentBills = [
    { id: 'BILL-1042', time: '11:42 AM', items: 'Gold Flake Kings (2), Chai (1)', total: '46.00', mode: 'CASH', customer: 'Counter Customer' },
    { id: 'BILL-1041', time: '11:28 AM', items: 'Classic Milds (1), Thums Up (1)', total: '40.00', mode: 'UPI', customer: 'Sonu Bhai' },
    { id: 'BILL-1040', time: '11:15 AM', items: 'Maggi Masala (2), Gold Flake (1)', total: '88.00', mode: 'UDHAAR', customer: 'Ramesh Sharma' },
    { id: 'BILL-1039', time: '10:55 AM', items: 'Lays Chips (2), Sting Drink (1)', total: '40.00', mode: 'CASH', customer: 'Counter Customer' },
    { id: 'BILL-1038', time: '10:30 AM', items: 'Wills Navy Cut (1), Chai (2)', total: '34.00', mode: 'CASH', customer: 'Counter Customer' },
  ];

  const weeklyBars = [
    { day: 'Mon', sales: 5200, label: '₹5,200' },
    { day: 'Tue', sales: 6100, label: '₹6,100' },
    { day: 'Wed', sales: 4800, label: '₹4,800' },
    { day: 'Thu', sales: 7400, label: '₹7,400' },
    { day: 'Fri', sales: 8200, label: '₹8,200' },
    { day: 'Sat', sales: 9100, label: '₹9,100' },
    { day: 'Sun', sales: 6480, label: '₹6,480' },
  ];
  const maxSales = Math.max(...weeklyBars.map((b) => b.sales));

  return (
    <div className="space-y-4">
      {/* Top Shop Bar */}
      <div className="flex items-center justify-between border-b border-border pb-3">
        <div>
          <h1 className="text-base font-bold text-foreground">{t('shopLedgerAccounts')}</h1>
          <p className="text-xs text-muted">Ramesh Kirana • {t('dailyCashBalance')}</p>
        </div>
        <div className="flex items-center space-x-2">
          <Link
            to="/pos"
            className="h-8 px-3 bg-primary text-primaryForeground font-semibold text-xs rounded-[6px] flex items-center justify-center hover:opacity-90 cursor-pointer"
          >
            + {t('newBill')} (F2)
          </Link>
          <Link
            to="/customers"
            className="h-8 px-3 border border-border bg-surface hover:bg-surfaceHover text-foreground font-medium text-xs rounded-[6px] flex items-center justify-center cursor-pointer"
          >
            {t('viewCredit')}
          </Link>
        </div>
      </div>

      {/* KPI Numbers Grid - Plain & Dense */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {metrics.map((m, idx) => (
          <div
            key={idx}
            className="p-3 border border-border bg-surface rounded-[4px] flex flex-col justify-between"
          >
            <div className="text-xs text-muted font-medium">{m.label}</div>
            <div className="text-xl font-bold font-mono text-foreground tracking-tight my-1 tabular-nums">
              {m.value}
            </div>
            <div className="text-[11px] text-muted truncate">{m.hint}</div>
          </div>
        ))}
      </div>

      {/* Weekly Earnings Bar Chart - Minimal Black/Gray */}
      <div className="border border-border bg-surface rounded-[4px] p-3 space-y-2">
        <div className="flex items-center justify-between text-xs">
          <span className="font-semibold text-foreground">{t('weeklySales')}</span>
          <span className="font-mono text-muted">{t('weeklySalesTotal')}</span>
        </div>
        <div className="grid grid-cols-7 gap-2 pt-3 items-end h-28 border-b border-border pb-1">
          {weeklyBars.map((bar) => {
            const heightPct = Math.round((bar.sales / maxSales) * 100);
            return (
              <div key={bar.day} className="flex flex-col items-center justify-end h-full group">
                <span className="text-[10px] font-mono text-muted mb-1 tabular-nums">{bar.label}</span>
                <div
                  style={{ height: `${heightPct}%` }}
                  className="w-full bg-slate-700 dark:bg-slate-300 rounded-[2px] transition-all hover:bg-foreground"
                ></div>
                <span className="text-[11px] font-semibold text-muted mt-1.5">{bar.day}</span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Recent Bills - Dense Table with Sticky Header */}
      <div className="border border-border bg-surface rounded-[4px] overflow-hidden">
        <div className="p-3 border-b border-border flex items-center justify-between">
          <span className="text-xs font-semibold text-foreground">{t('recentBills')}</span>
          <Link to="/reports" className="text-xs text-muted hover:text-foreground underline">
            {t('viewAllBills')}
          </Link>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left table-dense">
            <thead className="bg-background text-muted sticky top-0">
              <tr>
                <th className="w-24">Bill No</th>
                <th className="w-20">Time</th>
                <th>{t('customerProduct')}</th>
                <th className="w-20">Mode</th>
                <th className="w-28 text-right">{t('amountRupees')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {recentBills.map((b) => (
                <tr key={b.id} className="hover:bg-surfaceHover">
                  <td className="font-mono font-semibold text-xs text-foreground">{b.id}</td>
                  <td className="text-muted text-xs">{b.time}</td>
                  <td>
                    <div className="text-foreground text-xs font-medium">{b.customer}</div>
                    <div className="text-[11px] text-muted truncate max-w-xs">{b.items}</div>
                  </td>
                  <td>
                    <span className="text-[11px] font-mono uppercase px-1.5 py-0.5 border border-border rounded-[2px] text-foreground">
                      {(b.mode === 'UDHAAR' ? t('udhaar') : b.mode).toUpperCase()}
                    </span>
                  </td>
                  <td className="text-right font-mono font-bold text-sm text-foreground tabular-nums">
                    ₹{b.total}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
