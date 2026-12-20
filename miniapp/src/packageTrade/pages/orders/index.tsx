import { Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { Price } from '../../../components/Price'
import { request } from '../../../services/request'

interface Order {
  order_no: string
  status: string
  pay_amount: number
  items: { title: string; qty: number }[]
}

const statusText: Record<string, string> = {
  pending_pay: '待支付',
  paid: '已支付',
  fulfilling: '待收货',
  completed: '已完成',
  closed: '已关闭',
  refunding: '退款中',
  refunded: '已退款'
}

export default function OrdersPage() {
  const [orders, setOrders] = useState<Order[]>([])
  useDidShow(() => {
    request<Order[]>('/api/orders').then(setOrders).catch(() => setOrders([]))
  })
  return (
    <View className='page'>
      {orders.length === 0 ? <View className='empty'>还没有订单</View> : orders.map((order) => (
        <View className='card' key={order.order_no} onClick={() => Taro.navigateTo({ url: `/packageTrade/pages/order-detail/index?order_no=${order.order_no}` })}>
          <View className='row'>
            <Text className='muted'>{order.order_no}</Text>
            <Text>{statusText[order.status] || order.status}</Text>
          </View>
          <Text style={{ display: 'block', margin: '12px 0' }}>{order.items.map((item) => `${item.title} x${item.qty}`).join('、')}</Text>
          <Price cents={order.pay_amount} />
        </View>
      ))}
    </View>
  )
}
