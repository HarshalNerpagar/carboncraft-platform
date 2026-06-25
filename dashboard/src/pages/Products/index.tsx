/**
 * Products Catalog Management Page
 */

import { useState, useMemo } from 'react';
import {
  Package,
  Plus,
  Search,
  Edit,
  Trash2,
  AlertTriangle,
  RefreshCw,
  Loader2,
} from 'lucide-react';
import clsx from 'clsx';

import Card from '../../components/ui/Card';
import Button from '../../components/ui/Button';
import { ProductModal } from './components/ProductModal';
import {
  useProducts,
  useUpdateProductStock,
  useDeleteProduct,
} from '../../hooks/useProducts';

interface Product {
  id: string;
  sku?: string;
  name: string;
  slug: string;
  description: string | null;
  card_type: string;
  base_price: number;
  diy_price: number;
  full_service_price: number;
  is_active: boolean;
  is_featured: boolean;
  display_order: number;
  image_url: string | null;
  gallery_urls: string[];
  features: string[];
  stock?: number;
  has_nfc?: boolean;
  created_at: string;
  updated_at: string;
}

const cardTypeDisplay: Record<string, string> = {
  matte_black: 'Matte Black',
  glossy: 'Glossy',
  gold: 'Gold',
  rose_gold: 'Rose Gold',
  custom: 'Custom',
};

export default function ProductsPage() {
  const [search, setSearch] = useState('');
  const [showModal, setShowModal] = useState(false);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);

  const { data: productsData, isLoading, refetch } = useProducts(1, false);
  const updateStock = useUpdateProductStock();
  const deleteProduct = useDeleteProduct();

  const products = productsData?.items || [];

  // Filter products based on search
  const filteredProducts = useMemo(() => {
    if (!search) return products;
    const query = search.toLowerCase();
    return products.filter(
      (p) =>
        p.name.toLowerCase().includes(query) ||
        p.card_type.toLowerCase().includes(query) ||
        (p.sku || '').toLowerCase().includes(query)
    );
  }, [products, search]);

  // Find low stock products
  const lowStockProducts = products.filter((p) => (p.stock || 0) < 10 && p.is_active);

  const handleEdit = (product: Product) => {
    setEditingProduct(product);
    setShowModal(true);
  };

  const handleCreate = () => {
    setEditingProduct(null);
    setShowModal(true);
  };

  const handleDelete = async (product: Product) => {
    if (window.confirm(`Deactivate "${product.name}"?`)) {
      try {
        await deleteProduct.mutateAsync(product.id);
        refetch();
      } catch (error) {
        console.error('Failed to delete product:', error);
      }
    }
  };

  const handleStockChange = async (productId: string, change: number) => {
    try {
      await updateStock.mutateAsync({ productId, quantityChange: change });
      refetch();
    } catch (error) {
      console.error('Failed to update stock:', error);
    }
  };

  return (
    <div className="p-4 sm:p-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-0 mb-4 sm:mb-6">
        <div className="flex items-center gap-3">
          <div className="w-8 h-8 sm:w-10 sm:h-10 bg-primary-50 rounded-lg flex items-center justify-center flex-shrink-0">
            <Package className="w-4 h-4 sm:w-5 sm:h-5 text-primary-600" />
          </div>
          <div>
            <h1 className="text-xl sm:text-2xl font-semibold text-gray-900">Products</h1>
            <p className="text-sm text-gray-500">Manage your product catalog</p>
          </div>
        </div>

        <div className="flex items-center gap-2 sm:gap-3">
          <button
            onClick={() => refetch()}
            className="p-2 text-gray-500 hover:bg-gray-100 active:bg-gray-200 rounded-lg transition-colors"
            title="Refresh"
          >
            <RefreshCw className="w-5 h-5" />
          </button>
          <Button onClick={handleCreate} className="flex-1 sm:flex-none">
            <Plus className="w-4 h-4 mr-1 sm:mr-2" />
            <span className="hidden sm:inline">Add Product</span>
            <span className="sm:hidden">Add</span>
          </Button>
        </div>
      </div>

      {/* Low Stock Warning */}
      {lowStockProducts.length > 0 && (
        <Card className="mb-4 sm:mb-6 !bg-yellow-50 !border-yellow-200 !p-3 sm:!p-4">
          <div className="flex items-center gap-2 text-yellow-800 mb-2">
            <AlertTriangle className="w-4 h-4 sm:w-5 sm:h-5" />
            <span className="font-medium text-sm sm:text-base">Low Stock Alert</span>
          </div>
          <div className="flex flex-wrap gap-1.5 sm:gap-2">
            {lowStockProducts.map((p) => (
              <span
                key={p.id}
                className="px-2 py-0.5 sm:py-1 bg-yellow-100 text-yellow-800 text-xs sm:text-sm rounded"
              >
                {p.name}: {p.stock || 0} left
              </span>
            ))}
          </div>
        </Card>
      )}

      {/* Search */}
      <div className="relative mb-4 sm:mb-6">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
        <input
          type="text"
          placeholder="Search products..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="w-full sm:max-w-md pl-10 pr-4 py-2.5 sm:py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 text-sm"
        />
      </div>

      {/* Products Grid */}
      {isLoading ? (
        <div className="flex items-center justify-center h-64">
          <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
        </div>
      ) : filteredProducts.length === 0 ? (
        <div className="flex flex-col items-center justify-center h-64">
          <Package className="w-12 h-12 text-gray-300 mb-4" />
          <p className="text-gray-500">No products found</p>
          {search && (
            <p className="text-sm text-gray-400 mt-1">Try a different search term</p>
          )}
        </div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3 sm:gap-4">
          {filteredProducts.map((product) => (
            <div
              key={product.id}
              className={clsx(
                'bg-white border rounded-lg overflow-hidden hover:shadow-md active:shadow-sm transition-shadow',
                !product.is_active && 'opacity-60'
              )}
            >
              {/* Product Image */}
              <div className="h-28 sm:h-40 bg-gray-100 flex items-center justify-center relative">
                {product.image_url ? (
                  <img
                    src={product.image_url}
                    alt={product.name}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <Package className="w-8 h-8 sm:w-12 sm:h-12 text-gray-300" />
                )}
                {product.is_featured && (
                  <span className="absolute top-1 sm:top-2 left-1 sm:left-2 px-1.5 sm:px-2 py-0.5 bg-primary-500 text-white text-[10px] sm:text-xs rounded">
                    Featured
                  </span>
                )}
                {!product.is_active && (
                  <span className="absolute top-1 sm:top-2 right-1 sm:right-2 px-1.5 sm:px-2 py-0.5 bg-gray-500 text-white text-[10px] sm:text-xs rounded">
                    Inactive
                  </span>
                )}
              </div>

              {/* Product Info */}
              <div className="p-2.5 sm:p-4">
                <div className="flex items-start justify-between mb-1 sm:mb-2">
                  <div className="min-w-0 flex-1">
                    <h3 className="font-medium text-gray-900 text-sm sm:text-base truncate">{product.name}</h3>
                    <p className="text-xs sm:text-sm text-gray-500 truncate">
                      {cardTypeDisplay[product.card_type] || product.card_type}
                    </p>
                  </div>
                  {product.has_nfc && (
                    <span className="px-1.5 sm:px-2 py-0.5 bg-purple-100 text-purple-700 text-[10px] sm:text-xs rounded flex-shrink-0 ml-1">
                      NFC
                    </span>
                  )}
                </div>

                {/* Price */}
                <div className="flex flex-wrap items-baseline gap-1 sm:gap-2 mb-2 sm:mb-3">
                  <span className="text-sm sm:text-lg font-semibold text-gray-900">
                    ₹{product.diy_price.toLocaleString()}
                  </span>
                  <span className="text-xs sm:text-sm text-gray-400">Self-Transfer</span>
                  <span className="text-xs sm:text-sm text-gray-500 hidden sm:inline">
                    / ₹{product.full_service_price.toLocaleString()} Full
                  </span>
                </div>

                {/* Stock */}
                {product.stock !== undefined && (
                  <div className="flex items-center justify-between mb-2 sm:mb-3">
                    <span
                      className={clsx(
                        'text-xs sm:text-sm',
                        product.stock < 10 ? 'text-red-600' : 'text-gray-600'
                      )}
                    >
                      Stock: {product.stock}
                    </span>
                    <div className="flex items-center gap-1">
                      <button
                        onClick={() => handleStockChange(product.id, -1)}
                        disabled={product.stock <= 0}
                        className="w-7 h-7 sm:w-6 sm:h-6 flex items-center justify-center border rounded hover:bg-gray-100 active:bg-gray-200 disabled:opacity-50 text-sm font-medium"
                      >
                        -
                      </button>
                      <button
                        onClick={() => handleStockChange(product.id, 1)}
                        className="w-7 h-7 sm:w-6 sm:h-6 flex items-center justify-center border rounded hover:bg-gray-100 active:bg-gray-200 text-sm font-medium"
                      >
                        +
                      </button>
                    </div>
                  </div>
                )}

                {/* Actions */}
                <div className="flex items-center gap-1.5 sm:gap-2 pt-2 sm:pt-3 border-t border-gray-100">
                  <button
                    onClick={() => handleEdit(product)}
                    className="flex-1 flex items-center justify-center gap-1 px-2 sm:px-3 py-2 sm:py-1.5 text-xs sm:text-sm text-primary-600 hover:bg-primary-50 active:bg-primary-100 rounded transition-colors"
                  >
                    <Edit className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                    Edit
                  </button>
                  <button
                    onClick={() => handleDelete(product)}
                    className="flex items-center justify-center gap-1 px-2 sm:px-3 py-2 sm:py-1.5 text-xs sm:text-sm text-red-600 hover:bg-red-50 active:bg-red-100 rounded transition-colors"
                  >
                    <Trash2 className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Product Modal */}
      {showModal && (
        <ProductModal
          product={editingProduct}
          onClose={() => {
            setShowModal(false);
            setEditingProduct(null);
          }}
          onSuccess={() => {
            setShowModal(false);
            setEditingProduct(null);
            refetch();
          }}
        />
      )}
    </div>
  );
}
