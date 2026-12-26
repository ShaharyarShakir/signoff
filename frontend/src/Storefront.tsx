// The shop around the chat. Decoration only: nothing here can be clicked.
// The facts come from docs/shop-facts.md.

const products = [
  {
    name: 'Electric kettle',
    price: '$45',
    tile: 'row-span-2',
    viewBox: '30 50 140 136',
    drawing: (
      <>
        <path className="fill-green" d="M70 80h60l12 80a8 8 0 0 1-8 9H66a8 8 0 0 1-8-9z" />
        <path className="fill-leaf" d="M74 76q26-20 52 0z" />
        <circle className="fill-green" cx="100" cy="61" r="5" />
        <path className="fill-green" d="M68 98 42 82l-6 9 27 38z" />
        <path className="fill-none stroke-leaf" d="M134 90h10q18 0 18 18v18q0 20-20 20" strokeWidth="9" strokeLinecap="round" />
        <rect className="fill-leaf" x="94" y="102" width="12" height="46" rx="6" />
        <rect className="fill-leaf" x="54" y="173" width="92" height="8" rx="4" />
      </>
    ),
  },
  {
    name: 'Pan set',
    price: '$80',
    tile: '',
    viewBox: '20 40 170 130',
    drawing: (
      <>
        <path className="fill-leaf" d="M46 66h76v12a20 20 0 0 1-20 20H66a20 20 0 0 1-20-20z" />
        <rect className="fill-leaf" x="118" y="67" width="46" height="9" rx="4.5" />
        <path className="fill-green" d="M28 106h112v18a28 28 0 0 1-28 28H56a28 28 0 0 1-28-28z" />
        <rect className="fill-green" x="134" y="108" width="52" height="11" rx="5.5" />
      </>
    ),
  },
  {
    name: 'Toaster',
    price: '$60',
    tile: '',
    viewBox: '20 40 170 130',
    drawing: (
      <>
        <rect className="fill-leaf" x="56" y="50" width="38" height="60" rx="11" />
        <rect className="fill-leaf" x="102" y="50" width="38" height="60" rx="11" />
        <rect className="fill-green" x="32" y="76" width="132" height="76" rx="18" />
        <rect className="fill-leaf" x="164" y="98" width="13" height="9" rx="3" />
        <circle className="fill-leaf" cx="142" cy="130" r="7" />
        <path className="fill-leaf" d="M50 156h18v7H50zM128 156h18v7h-18z" />
      </>
    ),
  },
]

export function Storefront({ chatOpen }: { chatOpen: boolean }) {
  return (
    // On a phone the open chat covers the shop, so hide it from screen readers too.
    <div className={`flex h-full flex-col overflow-y-auto ${chatOpen ? 'max-lg:invisible' : ''}`}>
      <header className="flex h-16 shrink-0 items-center justify-between gap-3 border-b border-line px-4 lg:px-8">
        <h1 className="text-xl font-extrabold text-green">Kettle &amp; Co</h1>
        <p className="text-sm text-muted">A fictional demo shop</p>
      </header>

      {/* The right padding keeps the products clear of the open chat. */}
      <div className={`flex flex-1 flex-col p-4 max-lg:pb-24 lg:p-8 ${chatOpen ? 'lg:pr-[27rem]' : ''}`}>
        <h2 className="text-3xl leading-tight font-semibold text-balance xl:text-4xl">
          Good tools for small kitchens
        </h2>
        <p className="mt-2 max-w-md text-muted">
          Standard shipping is $5, free over $50. Return unused items within 30 days, except sale items.
        </p>
        <ul className="mt-6 grid min-h-96 flex-1 grid-cols-2 grid-rows-2 gap-3 lg:max-h-[44rem]">
          {products.map((product) => (
            <li key={product.name} className={`flex min-h-0 flex-col rounded-2xl bg-tint p-4 ${product.tile}`}>
              {/* Absolute, so the drawing fits the tile instead of stretching it. */}
              <div className="relative flex-1">
                <svg aria-hidden="true" viewBox={product.viewBox} className="absolute size-full">
                  {product.drawing}
                </svg>
              </div>
              <p className="mt-3 flex flex-wrap gap-x-2">
                <span className="font-semibold">{product.name}</span>
                <span className="text-muted">{product.price}</span>
              </p>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
