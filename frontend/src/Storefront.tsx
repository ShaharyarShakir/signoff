// The shop around the chat. Decoration only: nothing here can be clicked.
// The facts come from docs/shop-facts.md.

const products = [
  {
    name: 'Electric kettle',
    price: '$45',
    background: 'fill-[#cfe3de]',
    drawing: (
      <>
        <path d="M34 54 38 27h24l4 27z" fill="#0f4c4a" />
        <path d="M62 31c14-4 15 14 4 17" fill="none" stroke="#0f4c4a" strokeWidth="4" />
        <path d="m37 33-11-5" stroke="#0f4c4a" strokeWidth="5" />
        <circle cx="50" cy="22" r="4" fill="#f2b632" />
      </>
    ),
  },
  {
    name: 'Pan set',
    price: '$80',
    background: 'fill-[#f8e2ae]',
    drawing: (
      <>
        <path d="M18 30h46v10q0 11-11 11H29q-11 0-11-11z" fill="#8c3b1f" />
        <path d="M64 33h24" stroke="#12302e" strokeWidth="5" />
      </>
    ),
  },
  {
    name: 'Toaster',
    price: '$60',
    background: 'fill-[#d6dfee]',
    drawing: (
      <>
        <path d="M36 14h28v16H36z" fill="#d79a4a" />
        <rect x="24" y="26" width="52" height="28" rx="7" fill="#35507f" />
        <circle cx="66" cy="42" r="3" fill="#f2b632" />
      </>
    ),
  },
]

export function Storefront({ chatOpen }: { chatOpen: boolean }) {
  return (
    // On a phone the open chat covers the shop, so hide it from screen readers too.
    <div className={`h-full overflow-y-auto ${chatOpen ? 'max-lg:invisible' : ''}`}>
      <header className="flex h-16 items-center justify-between gap-3 bg-teal px-4 text-white lg:px-8">
        <h1 className="text-xl font-extrabold">Kettle &amp; Co</h1>
        <p className="text-sm">A fictional demo shop</p>
      </header>

      {/* The right padding keeps the products clear of the open chat. */}
      <div className={`p-4 pb-24 lg:p-8 lg:pb-24 ${chatOpen ? 'lg:pr-[25rem]' : ''}`}>
        <h2 className="max-w-[12ch] text-4xl leading-none font-extrabold xl:text-5xl">
          Good tools for small kitchens
        </h2>
        <ul className="mt-6 grid max-w-3xl grid-cols-[repeat(auto-fit,minmax(6.5rem,1fr))] gap-3">
          {products.map((product) => (
            <li key={product.name} className="rounded-xl bg-white p-2">
              <svg aria-hidden="true" viewBox="0 0 100 66" className="w-full rounded-lg">
                <rect width="100" height="66" className={product.background} />
                {product.drawing}
              </svg>
              <p className="mt-2 leading-tight font-semibold">{product.name}</p>
              <p className="text-muted">{product.price}</p>
            </li>
          ))}
        </ul>
        <p className="mt-6 max-w-md text-sm text-muted">
          Standard shipping is $5, free over $50. Return unused items within 30 days of delivery.
          Sale items cannot be returned.
        </p>
      </div>
    </div>
  )
}
