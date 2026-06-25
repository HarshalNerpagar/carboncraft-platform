import { useState, useEffect, useMemo } from 'react';
import {
  X,
  Search,
  User,
  Package,
  MapPin,
  ChevronRight,
  ChevronLeft,
  Loader2,
  Check,
  MessageCircle,
  CheckCircle,
  PartyPopper,
} from 'lucide-react';
import clsx from 'clsx';
import type { Customer, CardType, ServiceType, OrderCreate } from '../../types';
import Button from '../ui/Button';
import Card from '../ui/Card';
import { useCustomers, useCustomer, useCreateOrder } from '../../hooks/useApi';

interface CreateOrderModalProps {
  isOpen: boolean;
  onClose: () => void;
  preselectedCustomerId?: string;
}

type Step = 'customer' | 'product' | 'details' | 'review' | 'success';

const cardTypeDisplay: Record<string, string> = {
  american_express: 'American Express',
  website_design: 'Website Design',
  custom_design: 'Custom Design',
};

const serviceTypeOptions: { value: ServiceType; label: string; description: string }[] = [
  {
    value: 'diy',
    label: 'Self-Transfer',
    description: 'Customer transfers chip themselves. Fast delivery, Insert/Pay enabled.',
  },
  {
    value: 'full_service',
    label: 'Full Service',
    description: 'Complete conversion by CarbonCraft. All functionalities work.',
  },
];

export default function CreateOrderModal({
  isOpen,
  onClose,
  preselectedCustomerId,
}: CreateOrderModalProps) {
  const [currentStep, setCurrentStep] = useState<Step>('customer');
  const [customerSearch, setCustomerSearch] = useState('');
  const [selectedCustomer, setSelectedCustomer] = useState<Customer | null>(null);
  const [createdOrderNumber, setCreatedOrderNumber] = useState<string | null>(null);
  const [formData, setFormData] = useState({
    cardType: 'american_express' as CardType,
    serviceType: 'diy' as ServiceType,
    quantity: 1,
    totalPrice: '',
    discount: '',
    advancePayment: '',
    shippingAddress: '',
    designDescription: '',
    specialInstructions: '',
    sendWhatsAppPayment: true, // Send WhatsApp payment by default
  });

  const { data: customersData, isLoading: customersLoading } = useCustomers(1, undefined, customerSearch);
  const { data: preselectedCustomerData } = useCustomer(preselectedCustomerId || '');
  const createOrder = useCreateOrder();

  const customers = customersData?.items || [];

  // Reset state when modal opens
  useEffect(() => {
    if (isOpen) {
      setFormData({
        cardType: 'american_express',
        serviceType: 'diy',
        quantity: 1,
        totalPrice: '',
        discount: '',
        advancePayment: '',
        shippingAddress: '',
        designDescription: '',
        specialInstructions: '',
        sendWhatsAppPayment: true,
      });

      // If we have a preselected customer, skip to product step
      if (preselectedCustomerId && preselectedCustomerData) {
        setSelectedCustomer(preselectedCustomerData);
        setCurrentStep('product');
      } else {
        setSelectedCustomer(null);
        setCurrentStep('customer');
      }
    }
  }, [isOpen, preselectedCustomerId, preselectedCustomerData]);

  // Calculate final price after discount
  const finalPrice = useMemo(() => {
    const total = parseFloat(formData.totalPrice) || 0;
    const discount = parseFloat(formData.discount) || 0;
    return Math.max(0, total - discount);
  }, [formData.totalPrice, formData.discount]);

  // Calculate balance after advance payment
  const balanceAmount = useMemo(() => {
    const advance = parseFloat(formData.advancePayment) || 0;
    return Math.max(0, finalPrice - advance);
  }, [finalPrice, formData.advancePayment]);

  const handleSubmit = async () => {
    if (!selectedCustomer) return;

    const orderData: OrderCreate = {
      customer_id: selectedCustomer.id,
      card_type: formData.cardType,
      card_design: cardTypeDisplay[formData.cardType] || formData.cardType,
      service_type: formData.serviceType,
      quantity: formData.quantity,
      unit_price: finalPrice / formData.quantity,
      discount_amount: parseFloat(formData.discount) || 0,
      advance_payment: parseFloat(formData.advancePayment) || 0,
      shipping_address: formData.shippingAddress || undefined,
      design_description: formData.designDescription || undefined,
      special_instructions: formData.specialInstructions || undefined,
      send_whatsapp_payment: formData.sendWhatsAppPayment && balanceAmount > 0,
    };

    try {
      const result = await createOrder.mutateAsync(orderData);
      setCreatedOrderNumber(result.order_number || result.id?.slice(0, 8) || 'New Order');
      setCurrentStep('success');
    } catch (error) {
      console.error('Failed to create order:', error);
    }
  };

  const handleCloseAfterSuccess = () => {
    setCreatedOrderNumber(null);
    onClose();
  };

  const steps: { key: Step; label: string; icon: React.ElementType }[] = [
    { key: 'customer', label: 'Customer', icon: User },
    { key: 'product', label: 'Product', icon: Package },
    { key: 'details', label: 'Details', icon: MapPin },
    { key: 'review', label: 'Review', icon: Check },
  ];

  const currentStepIndex = steps.findIndex((s) => s.key === currentStep);

  const canProceed = () => {
    switch (currentStep) {
      case 'customer':
        return !!selectedCustomer;
      case 'product':
        return true;
      case 'details':
        // Total Price is required
        return !!formData.totalPrice && parseFloat(formData.totalPrice) > 0;
      case 'review':
        return true;
      default:
        return false;
    }
  };

  const goNext = () => {
    const nextIndex = currentStepIndex + 1;
    if (nextIndex < steps.length) {
      setCurrentStep(steps[nextIndex].key);
    }
  };

  const goBack = () => {
    const prevIndex = currentStepIndex - 1;
    if (prevIndex >= 0) {
      setCurrentStep(steps[prevIndex].key);
    }
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 bg-black/50 flex items-center justify-center z-50 p-3 sm:p-4">
      <div className="bg-white rounded-xl shadow-xl w-full max-w-2xl max-h-[90dvh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between px-4 sm:px-6 py-4 border-b border-gray-200">
          <h2 className="text-lg font-semibold text-gray-900">Create New Order</h2>
          <button
            onClick={onClose}
            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        {/* Progress Steps */}
        <div className="px-4 sm:px-6 py-4 border-b border-gray-200">
          <div className="flex items-center justify-between">
            {steps.map((step, index) => (
              <div key={step.key} className="flex items-center">
                <div
                  className={clsx(
                    'flex items-center gap-2 px-2 sm:px-3 py-2 rounded-lg transition-colors',
                    currentStep === step.key
                      ? 'bg-primary-50 text-primary-700'
                      : index < currentStepIndex
                      ? 'text-green-600'
                      : 'text-gray-400'
                  )}
                >
                  <step.icon className="w-4 h-4 flex-shrink-0" />
                  <span className="hidden sm:inline text-sm font-medium">{step.label}</span>
                </div>
                {index < steps.length - 1 && (
                  <ChevronRight className="w-4 h-4 text-gray-300 mx-0.5 sm:mx-2" />
                )}
              </div>
            ))}
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-4 sm:p-6">
          {/* Step 1: Customer Selection */}
          {currentStep === 'customer' && (
            <div className="space-y-4">
              <div className="relative">
                <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
                <input
                  type="text"
                  placeholder="Search customers by name or phone..."
                  value={customerSearch}
                  onChange={(e) => setCustomerSearch(e.target.value)}
                  className="w-full pl-10 pr-4 py-3 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
              </div>

              {customersLoading ? (
                <div className="flex items-center justify-center py-12">
                  <Loader2 className="w-6 h-6 text-primary-500 animate-spin" />
                </div>
              ) : customers.length === 0 ? (
                <div className="text-center py-12">
                  <User className="w-12 h-12 text-gray-300 mx-auto mb-4" />
                  <p className="text-gray-500">No customers found</p>
                  <p className="text-sm text-gray-400">Try a different search term</p>
                </div>
              ) : (
                <div className="space-y-2 max-h-80 overflow-y-auto">
                  {customers.map((customer) => (
                    <button
                      key={customer.id}
                      onClick={() => setSelectedCustomer(customer)}
                      className={clsx(
                        'w-full flex items-center gap-4 p-4 rounded-lg border transition-colors text-left',
                        selectedCustomer?.id === customer.id
                          ? 'border-primary-500 bg-primary-50'
                          : 'border-gray-200 hover:border-gray-300 hover:bg-gray-50'
                      )}
                    >
                      <div className="w-10 h-10 bg-gray-100 rounded-full flex items-center justify-center">
                        <User className="w-5 h-5 text-gray-500" />
                      </div>
                      <div className="flex-1">
                        <p className="font-medium text-gray-900">
                          {customer.name || 'Unknown'}
                        </p>
                        <p className="text-sm text-gray-500">{customer.phone}</p>
                      </div>
                      {selectedCustomer?.id === customer.id && (
                        <Check className="w-5 h-5 text-primary-600" />
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Step 2: Product Configuration */}
          {currentStep === 'product' && (
            <div className="space-y-4">
              {/* Card Type */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Card Type
                </label>
                <select
                  value={formData.cardType}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      cardType: e.target.value as CardType,
                    }))
                  }
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                >
                  {Object.entries(cardTypeDisplay).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </div>

              {/* Service Type */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Service Type
                </label>
                <div className="grid grid-cols-2 gap-3">
                  {serviceTypeOptions.map((option) => (
                    <button
                      key={option.value}
                      onClick={() =>
                        setFormData((prev) => ({
                          ...prev,
                          serviceType: option.value,
                        }))
                      }
                      className={clsx(
                        'p-3 rounded-lg border text-left transition-colors',
                        formData.serviceType === option.value
                          ? 'border-primary-500 bg-primary-50'
                          : 'border-gray-200 hover:border-gray-300'
                      )}
                    >
                      <p className="font-medium text-gray-900 text-sm">
                        {option.label}
                      </p>
                      <p className="text-xs text-gray-500 mt-1">
                        {option.description}
                      </p>
                    </button>
                  ))}
                </div>
              </div>

              {/* Quantity */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Quantity
                </label>
                <input
                  type="number"
                  min="1"
                  max="10"
                  value={formData.quantity}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      quantity: parseInt(e.target.value) || 1,
                    }))
                  }
                  onWheel={(e) => e.currentTarget.blur()}
                  className="w-24 px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                />
              </div>
            </div>
          )}

          {/* Step 3: Order Details */}
          {currentStep === 'details' && (
            <div className="space-y-4">
              {/* Pricing Section */}
              <div className="bg-gray-50 rounded-lg p-4 space-y-4">
                <h4 className="font-medium text-gray-900">Pricing</h4>

                {/* Total Price - Required */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Total Price <span className="text-red-500">*</span>
                  </label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500">₹</span>
                    <input
                      type="number"
                      placeholder="Enter total price"
                      value={formData.totalPrice}
                      onChange={(e) =>
                        setFormData((prev) => ({ ...prev, totalPrice: e.target.value }))
                      }
                      onWheel={(e) => e.currentTarget.blur()}
                      className="w-full pl-8 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                </div>

                {/* Discount */}
                <div>
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Discount Amount
                  </label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500">₹</span>
                    <input
                      type="number"
                      placeholder="0"
                      value={formData.discount}
                      onChange={(e) =>
                        setFormData((prev) => ({ ...prev, discount: e.target.value }))
                      }
                      onWheel={(e) => e.currentTarget.blur()}
                      className="w-full pl-8 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                </div>

                {/* Final Price Display */}
                {formData.totalPrice && (
                  <div className="flex justify-between items-center pt-2 border-t border-gray-200">
                    <span className="text-sm font-medium text-gray-700">Final Price</span>
                    <span className="text-lg font-semibold text-primary-600">
                      ₹{finalPrice.toLocaleString()}
                    </span>
                  </div>
                )}

                {/* Advance Payment */}
                <div className="pt-2 border-t border-gray-200">
                  <label className="block text-sm font-medium text-gray-700 mb-2">
                    Advance Payment (to collect)
                  </label>
                  <div className="relative">
                    <span className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-500">₹</span>
                    <input
                      type="number"
                      placeholder="0"
                      value={formData.advancePayment}
                      onChange={(e) =>
                        setFormData((prev) => ({ ...prev, advancePayment: e.target.value }))
                      }
                      onWheel={(e) => e.currentTarget.blur()}
                      className="w-full pl-8 pr-4 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500"
                    />
                  </div>
                  {formData.advancePayment && parseFloat(formData.advancePayment) > 0 && (
                    <p className="text-sm text-gray-500 mt-2">
                      Balance (after production): <span className="font-medium text-gray-900">₹{balanceAmount.toLocaleString()}</span>
                    </p>
                  )}
                </div>
              </div>

              {/* Shipping Address */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Shipping Address
                </label>
                <textarea
                  rows={3}
                  placeholder="Enter complete shipping address..."
                  value={formData.shippingAddress}
                  onChange={(e) =>
                    setFormData((prev) => ({ ...prev, shippingAddress: e.target.value }))
                  }
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
                />
              </div>

              {/* Design Description */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Design Description
                </label>
                <textarea
                  rows={2}
                  placeholder="Any specific design requirements..."
                  value={formData.designDescription}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      designDescription: e.target.value,
                    }))
                  }
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
                />
              </div>

              {/* Special Instructions */}
              <div>
                <label className="block text-sm font-medium text-gray-700 mb-2">
                  Special Instructions
                </label>
                <textarea
                  rows={2}
                  placeholder="Any special handling or delivery instructions..."
                  value={formData.specialInstructions}
                  onChange={(e) =>
                    setFormData((prev) => ({
                      ...prev,
                      specialInstructions: e.target.value,
                    }))
                  }
                  className="w-full px-3 py-2 border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 resize-none"
                />
              </div>
            </div>
          )}

          {/* Step 4: Review */}
          {currentStep === 'review' && (
            <div className="space-y-4">
              {/* Customer Summary */}
              <Card className="!p-4">
                <div className="flex items-center gap-4">
                  <div className="w-12 h-12 bg-primary-100 rounded-full flex items-center justify-center">
                    <User className="w-6 h-6 text-primary-600" />
                  </div>
                  <div>
                    <p className="font-medium text-gray-900">
                      {selectedCustomer?.name || 'Unknown Customer'}
                    </p>
                    <p className="text-sm text-gray-500">{selectedCustomer?.phone}</p>
                  </div>
                </div>
              </Card>

              {/* Order Summary */}
              <Card className="!p-4">
                <h4 className="font-medium text-gray-900 mb-3">Order Summary</h4>
                <div className="space-y-2 text-sm">
                  <div className="flex justify-between">
                    <span className="text-gray-500">Card Type</span>
                    <span className="text-gray-900">
                      {cardTypeDisplay[formData.cardType]}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-gray-500">Service Type</span>
                    <span className="text-gray-900 capitalize">
                      {formData.serviceType.replace('_', ' ')}
                    </span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-gray-500">Quantity</span>
                    <span className="text-gray-900">{formData.quantity}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-gray-500">Total Price</span>
                    <span className="text-gray-900">
                      ₹{parseFloat(formData.totalPrice || '0').toLocaleString()}
                    </span>
                  </div>
                  {formData.discount && parseFloat(formData.discount) > 0 && (
                    <div className="flex justify-between text-green-600">
                      <span>Discount</span>
                      <span>-₹{parseFloat(formData.discount).toLocaleString()}</span>
                    </div>
                  )}
                  <div className="flex justify-between pt-2 border-t border-gray-200 font-medium">
                    <span className="text-gray-900">Final Amount</span>
                    <span className="text-primary-600">
                      ₹{finalPrice.toLocaleString()}
                    </span>
                  </div>
                </div>
              </Card>

              {/* Payment Summary */}
              <Card className="!p-4">
                <h4 className="font-medium text-gray-900 mb-3">Payment Plan</h4>
                <div className="space-y-2 text-sm">
                  {formData.advancePayment && parseFloat(formData.advancePayment) > 0 ? (
                    <>
                      <div className="flex justify-between text-orange-600">
                        <span>Advance (to collect now)</span>
                        <span>₹{parseFloat(formData.advancePayment).toLocaleString()}</span>
                      </div>
                      <div className="flex justify-between text-gray-500">
                        <span>Balance (after production)</span>
                        <span>₹{balanceAmount.toLocaleString()}</span>
                      </div>
                    </>
                  ) : (
                    <div className="flex justify-between text-orange-600 font-medium">
                      <span>Full Payment (to collect)</span>
                      <span>₹{finalPrice.toLocaleString()}</span>
                    </div>
                  )}

                  {/* WhatsApp Payment Option */}
                  <div className="pt-3 mt-3 border-t border-gray-200">
                    <label className="flex items-start gap-3 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={formData.sendWhatsAppPayment}
                        onChange={(e) =>
                          setFormData((prev) => ({
                            ...prev,
                            sendWhatsAppPayment: e.target.checked,
                          }))
                        }
                        className="mt-1 w-4 h-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                      />
                      <div className="flex-1">
                        <div className="flex items-center gap-2">
                          <MessageCircle className="w-4 h-4 text-green-600" />
                          <span className="font-medium text-gray-900">
                            Send WhatsApp Payment Request
                          </span>
                        </div>
                        <p className="text-xs text-gray-500 mt-1">
                          {formData.advancePayment && parseFloat(formData.advancePayment) > 0
                            ? `Customer will receive advance payment request (₹${parseFloat(formData.advancePayment).toLocaleString()}) via WhatsApp`
                            : `Customer will receive full payment request (₹${finalPrice.toLocaleString()}) via WhatsApp`
                          }
                        </p>
                      </div>
                    </label>
                  </div>
                </div>
              </Card>

              {/* Shipping Address */}
              {formData.shippingAddress && (
                <Card className="!p-4">
                  <h4 className="font-medium text-gray-900 mb-2">Shipping Address</h4>
                  <p className="text-sm text-gray-600">{formData.shippingAddress}</p>
                </Card>
              )}

              {/* Notes */}
              {(formData.designDescription || formData.specialInstructions) && (
                <Card className="!p-4">
                  <h4 className="font-medium text-gray-900 mb-2">Notes</h4>
                  {formData.designDescription && (
                    <div className="mb-2">
                      <p className="text-xs text-gray-500">Design Description</p>
                      <p className="text-sm text-gray-600">{formData.designDescription}</p>
                    </div>
                  )}
                  {formData.specialInstructions && (
                    <div>
                      <p className="text-xs text-gray-500">Special Instructions</p>
                      <p className="text-sm text-gray-600">
                        {formData.specialInstructions}
                      </p>
                    </div>
                  )}
                </Card>
              )}
            </div>
          )}

          {/* Step 5: Success */}
          {currentStep === 'success' && (
            <div className="text-center py-8">
              <div className="w-20 h-20 bg-green-100 rounded-full flex items-center justify-center mx-auto mb-6 animate-bounce">
                <CheckCircle className="w-10 h-10 text-green-600" />
              </div>
              <h3 className="text-2xl font-bold text-gray-900 mb-2">
                Order Created Successfully!
              </h3>
              <p className="text-gray-600 mb-2">
                Order <span className="font-semibold text-primary-600">{createdOrderNumber}</span> has been created.
              </p>
              {formData.sendWhatsAppPayment && (
                <p className="text-sm text-green-600 flex items-center justify-center gap-2 mb-6">
                  <MessageCircle className="w-4 h-4" />
                  Payment request sent via WhatsApp
                </p>
              )}

              <div className="bg-gray-50 rounded-lg p-4 max-w-sm mx-auto mb-6">
                <div className="text-sm text-gray-600 space-y-1">
                  <div className="flex justify-between">
                    <span>Customer</span>
                    <span className="font-medium text-gray-900">{selectedCustomer?.name || selectedCustomer?.phone}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Amount</span>
                    <span className="font-medium text-gray-900">₹{finalPrice.toLocaleString()}</span>
                  </div>
                  <div className="flex justify-between">
                    <span>Card Type</span>
                    <span className="font-medium text-gray-900">{cardTypeDisplay[formData.cardType]}</span>
                  </div>
                </div>
              </div>

              <Button onClick={handleCloseAfterSuccess} className="px-8">
                Done
              </Button>
            </div>
          )}
        </div>

        {/* Footer - Hide on success step */}
        {currentStep !== 'success' && (
          <div className="flex items-center justify-between px-6 py-4 border-t border-gray-200">
            <Button
              variant="secondary"
              onClick={currentStepIndex === 0 ? onClose : goBack}
            >
              <ChevronLeft className="w-4 h-4 mr-1" />
              {currentStepIndex === 0 ? 'Cancel' : 'Back'}
            </Button>

            {currentStep === 'review' ? (
              <Button
                onClick={handleSubmit}
                disabled={createOrder.isPending}
              >
                {createOrder.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Creating...
                  </>
                ) : (
                  'Create Order'
                )}
              </Button>
            ) : (
              <Button onClick={goNext} disabled={!canProceed()}>
                Next
                <ChevronRight className="w-4 h-4 ml-1" />
              </Button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
