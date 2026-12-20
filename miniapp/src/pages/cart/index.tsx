import { Button, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { Price } from '../../components/Price'
import { ensureLogin, getToken, request } from '../../services/request'

interface CartItem {
  sku_id: number
  title: string
  qty: number
  sale_price: number
  line_amount: number
}

export default function CartPage() {
  const [items, setItems] = useState<CartItem[]>([])
  const [amount, setAmount] = useState(0)

  function load() {
    if (!getToken()) {
      setItems([])
      return
    }
    request<{ items: CartItem[]; goods_amount: number }>('/api/cart').then((data) => {
      setItems(data.items)
      setAmount(data.goods_amount)
    }).catch(() => setItems([]))
  }

  useDidShow(load)

  async function change(skuId: number, qty: number) {
    await request(`/api/cart/items/${skuId}`, { method: 'PATCH', data: { qty } })
    load()
  }

  function checkout() {
    if (!ensureLogin() || items.length === 0) return
    Taro.setStorageSync('checkout_items', JSON.stringify(items.map((item) => ({ sku_id: item.sku_id, qty: item.qty }))))
    Taro.navigateTo({ url: '/packageTrade/pages/checkout/index' })
  }

  return (
    <View className='page' style={{ paddingBottom: '140px' }}>
      {items.length === 0 ? <View className='empty'>购物车是空的</View> : items.map((item) => (
        <View className='card' key={item.sku_id}>
          <Text className='title'>{item.title}</Text>
          <View className='row' style={{ marginTop: '16px' }}>
            <Price cents={item.sale_price} />
            <View className='row' style={{ gap: '16px' }}>
              <Text className='chip' onClick={() => change(item.sku_id, item.qty - 1)}>-</Text>
              <Text>{item.qty}</Text>
              <Text className='chip' onClick={() => change(item.sku_id, item.qty + 1)}>+</Text>
            </View>
          </View>
        </View>
      ))}
      <View className='bottom-bar'>
        <View style={{ flex: 1 }}>
          <Text className='muted'>合计</Text>
          <Price cents={amount} large />
        </View>
        <Button className='btn' onClick={checkout}>去结算</Button>
      </View>
    </View>
  )
}
