// The shop around the chat. Decoration only: nothing here can be clicked.
// The facts come from docs/shop-facts.md.

// Free photos from Unsplash (unsplash.com/license), cropped, brand name removed.
// Kettle: unsplash.com/photos/NqXcrMavOuU and toaster: /Y36vCX67jNg, by Fred Kleber.
// Pan set: unsplash.com/photos/AOVtEuU9UGc, by Cooker King.
import kettle from './photos/kettle.webp'
import panSet from './photos/pan-set.webp'
import toaster from './photos/toaster.webp'

// `position` keeps the product in view when the photo is cut to fit its tile.
const products = [
  { name: 'Electric kettle', price: '$45', photo: kettle, tile: 'row-span-2', position: 'object-[80%_50%]' },
  { name: 'Pan set', price: '$80', photo: panSet, tile: '', position: 'object-center' },
  { name: 'Toaster', price: '$60', photo: toaster, tile: '', position: 'object-[85%_50%]' },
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
          Standard shipping is $5, free over $50. Return unused items within 30 days of delivery, except sale items.
        </p>
        <ul className="mt-6 grid min-h-96 max-w-2xl flex-1 grid-cols-2 grid-rows-2 gap-3 lg:max-h-[44rem]">
          {products.map((product) => (
            <li
              key={product.name}
              className={`flex flex-col overflow-hidden rounded-2xl border border-line bg-white ${product.tile}`}
            >
              {/* Absolute, so the photo fits the tile instead of stretching it. */}
              <div className="relative flex-1">
                {/* No alt text: the name is right below. */}
                <img src={product.photo} alt="" className={`absolute size-full object-cover ${product.position}`} />
              </div>
              <p className="flex flex-wrap gap-x-1 px-3 py-3 lg:gap-x-2 lg:px-4">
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
