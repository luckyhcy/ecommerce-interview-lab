import { Button, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { CouponCard } from '../../../components/CouponCard'
import { Price } from '../../../components/Price'
import { Skeleton } from '../../../components/Skeleton'
import { request } from '../../../services/request'

interface Address {
  id: number
  name: string
  phone: string
  province: string
  city: string
  district: string
  detail: string
  is_default: number
}

interface Quote {
  token: string
  pay_amount: number
  goods_amount: number
  discount_amount: number
  discounts: { type: string; amount: number }[]
  coupons: { id: number; name: string; threshold: number; discount: number; status: string }[]
}

const discountName: Record<string, string> = {
  activity_price: '活动价',
  limited_discount: '限时折扣',
  full_reduction: '满减',
  coupon: '优惠券'
}

export default function CheckoutPage() {
  const [quote, setQuote] = useState<Quote | null>(null)
  const [address, setAddress] = useState<Address | null>(null)
  const [couponId, setCouponId] = useState<number | null>(null)
  const items = JSON.parse(Taro.getStorageSync('checkout_items') || '[]') as { sku_id: number; qty: number }[]

  async function load(nextCoupon: number | null) {
    const addresses = await request<Address[]>('/api/addresses')
    setAddress(addresses.find((item) => item.is_default) || addresses[0] || null)
    const data = await request<Quote>('/api/checkout/preview', {
      method: 'POST',
      data: { items, user_coupon_id: nextCoupon }
    })
    setQuote(data)
  }

  useDidShow(() => {
    load(couponId).catch(() => setQuote(null))
  })

  async function submit() {
    if (!address || !quote) {
      Taro.showToast({ title: '请先添加地址', icon: 'none' })
      return
    }
    const order = await request<{ order_no: string }>('/api/orders', {
      method: 'POST',
      header: { 'Idempotency-Key': `${Date.now()}-${address.id}` },
      data: { address_id: address.id, items, user_coupon_id: couponId, quote_token: quote.token }
    })
    Taro.redirectTo({ url: `/packageTrade/pages/pay/index?order_no=${order.order_no}` })
  }

  if (!quote) return <View className='page'><Skeleton lines={3} /></View>

  return (
    <View className='page' style={{ paddingBottom: '140px' }}>
      <View className='card' onClick={() => Taro.navigateTo({ url: '/packageUser/pages/address/index' })}>
        {address ? (
          <View>
            <Text className='title'>{address.name} {address.phone}</Text>
            <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>{address.province}{address.city}{address.district}{address.detail}</Text>
          </View>
        ) : <Text>请添加收货地址</Text>}
      </View>
      <View className='card'>
        <View className='row'><Text>商品金额</Text><Price cents={quote.goods_amount} /></View>
        {quote.discounts.map((item) => (
          <View className='row' key={item.type} style={{ marginTop: '12px' }}>
            <Text className='muted'>{discountName[item.type] || item.type}</Text>
            <Text className='price'>-¥{(item.amount / 100).toFixed(2)}</Text>
          </View>
        ))}
        <View className='row' style={{ marginTop: '16px' }}><Text className='title'>应付</Text><Price cents={quote.pay_amount} large /></View>
      </View>
      {quote.coupons.filter((item) => item.status === 'unused').map((item) => (
        <CouponCard
          key={item.id}
          name={item.name}
          threshold={item.threshold}
          discount={item.discount}
          action={couponId === item.id ? '已选' : '使用'}
          onClick={() => {
            const next = couponId === item.id ? null : item.id
            setCouponId(next)
            load(next)
          }}
        />
      ))}
      <View className='bottom-bar'>
        <Button className='btn btn-block btn-danger' onClick={submit}>提交订单</Button>
      </View>
    </View>
  )
}
