/**
 * Product Create/Edit Modal
 */

import { useState } from 'react';
import { X, Loader2 } from 'lucide-react';
import { useCreateProduct, useUpdateProduct } from '../../../hooks/useProducts';
import Button from '../../../components/ui/Button';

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

interface ProductModalProps {
  product?: Product | null;
  onClose: () => void;
  onSuccess: () => void;
}

export function ProductModal({ product, onClose, onSuccess }: ProductModalProps) {
  const isEdit = !!product;

  const [formData, setFormData] = useState({
    name: product?.name || '',
    slug: product?.slug || '',
    description: product?.description || '',
    card_type: product?.card_type || 'matte_black',
    base_price: product?.base_price || 2999,
    diy_price: product?.diy_price || 2999,
    full_service_price: product?.full_service_price || 3499,
    is_active: product?.is_active ?? true,
    is_featured: product?.is_featured || false,
    display_order: product?.display_order || 0,
    image_url: product?.image_url || '',
    features: product?.features?.join('\n') || '',
    stock: product?.stock || 100,
    has_nfc: product?.has_nfc || false,
  });

  const createProduct = useCreateProduct();
  const updateProduct = useUpdateProduct();

  const updateFormData = (updates: Partial<typeof formData>) => {
    setFormData((prev) => {
      const newData = { ...prev, ...updates };

      // Auto-generate slug from name
      if ('name' in updates && !isEdit) {
        newData.slug = updates.name
          ?.toLowerCase()
          .replace(/\s+/g, '-')
          .replace(/[^a-z0-9-]/g, '') || '';
      }

      return newData;
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();

    const payload = {
      name: formData.name,
      slug: formData.slug,
      description: formData.description || null,
      card_type: formData.card_type,
      base_price: formData.base_price,
      diy_price: formData.diy_price,
      full_service_price: formData.full_service_price,
      is_active: formData.is_active,
      is_featured: formData.is_featured,
      display_order: formData.display_order,
      image_url: formData.image_url || null,
      gallery_urls: [],
      features: formData.features.split('\n').filter((f) => f.trim()),
    };

    try {
      if (isEdit && product) {
        await updateProduct.mutateAsync({ id: product.id, updates: payload });
      } else {
        await createProduct.mutateAsync(payload as any);
      }
      onSuccess();
    } catch (error) {
      console.error('Failed to save product:', error);
    }
  };

  const isPending = createProduct.isPending || updateProduct.isPending;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
        <div className="px-6 py-4 border-b flex items-center justify-between sticky top-0 bg-white">
          <h2 className="text-lg font-semibold">
            {isEdit ? 'Edit Product' : 'Add New Product'}
          </h2>
          <button
            onClick={onClose}
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-4">
          {/* Name and Slug */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium mb-1">Name *</label>
              <input
                type="text"
                value={formData.name}
                onChange={(e) => updateFormData({ name: e.target.value })}
                className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                required
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1">Slug *</label>
              <input
                type="text"
                value={formData.slug}
                onChange={(e) => updateFormData({ slug: e.target.value })}
                className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                required
              />
            </div>
          </div>

          {/* Card Type */}
          <div>
            <label className="block text-sm font-medium mb-1">Card Type</label>
            <select
              value={formData.card_type}
              onChange={(e) => updateFormData({ card_type: e.target.value })}
              className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
            >
              <option value="matte_black">Matte Black</option>
              <option value="glossy">Glossy</option>
              <option value="gold">Gold</option>
              <option value="rose_gold">Rose Gold</option>
              <option value="custom">Custom</option>
            </select>
          </div>

          {/* Prices */}
          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="block text-sm font-medium mb-1">Base Price *</label>
              <input
                type="number"
                value={formData.base_price}
                onChange={(e) =>
                  updateFormData({ base_price: parseFloat(e.target.value) || 0 })
                }
                className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                required
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1">Self-Transfer Price *</label>
              <input
                type="number"
                value={formData.diy_price}
                onChange={(e) =>
                  updateFormData({ diy_price: parseFloat(e.target.value) || 0 })
                }
                className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                required
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1">Full Service *</label>
              <input
                type="number"
                value={formData.full_service_price}
                onChange={(e) =>
                  updateFormData({
                    full_service_price: parseFloat(e.target.value) || 0,
                  })
                }
                className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                required
              />
            </div>
          </div>

          {/* Stock and Display Order */}
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium mb-1">Stock</label>
              <input
                type="number"
                value={formData.stock}
                onChange={(e) =>
                  updateFormData({ stock: parseInt(e.target.value) || 0 })
                }
                className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                min="0"
              />
            </div>
            <div>
              <label className="block text-sm font-medium mb-1">Display Order</label>
              <input
                type="number"
                value={formData.display_order}
                onChange={(e) =>
                  updateFormData({ display_order: parseInt(e.target.value) || 0 })
                }
                className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                min="0"
              />
            </div>
          </div>

          {/* Checkboxes */}
          <div className="flex items-center gap-6">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={formData.is_active}
                onChange={(e) => updateFormData({ is_active: e.target.checked })}
                className="rounded text-primary-600 focus:ring-primary-500"
              />
              <span className="text-sm">Active</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={formData.is_featured}
                onChange={(e) => updateFormData({ is_featured: e.target.checked })}
                className="rounded text-primary-600 focus:ring-primary-500"
              />
              <span className="text-sm">Featured</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={formData.has_nfc}
                onChange={(e) => updateFormData({ has_nfc: e.target.checked })}
                className="rounded text-primary-600 focus:ring-primary-500"
              />
              <span className="text-sm">Has NFC</span>
            </label>
          </div>

          {/* Image URL */}
          <div>
            <label className="block text-sm font-medium mb-1">Image URL</label>
            <input
              type="url"
              value={formData.image_url}
              onChange={(e) => updateFormData({ image_url: e.target.value })}
              className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
              placeholder="https://..."
            />
          </div>

          {/* Description */}
          <div>
            <label className="block text-sm font-medium mb-1">Description</label>
            <textarea
              value={formData.description}
              onChange={(e) => updateFormData({ description: e.target.value })}
              rows={3}
              className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
            />
          </div>

          {/* Features */}
          <div>
            <label className="block text-sm font-medium mb-1">
              Features (one per line)
            </label>
            <textarea
              value={formData.features}
              onChange={(e) => updateFormData({ features: e.target.value })}
              rows={3}
              className="w-full px-3 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
              placeholder="Premium metal construction&#10;Laser engraving&#10;UV printing"
            />
          </div>

          {/* Actions */}
          <div className="flex justify-end gap-3 pt-4">
            <Button type="button" variant="secondary" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" disabled={isPending}>
              {isPending ? (
                <>
                  <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                  Saving...
                </>
              ) : (
                'Save Product'
              )}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
