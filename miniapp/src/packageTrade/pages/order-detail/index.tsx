import { Button, Text, View } from '@tarojs/components'
import Taro, { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { Price } from '../../../components/Price'
import { request } from '../../../services/request'

interface OrderDetail {
  order_no: string
  status: string
  pay_amount: number
  address: { name: string; phone: string; detail: string }
  items: { title: string; spec: string; qty: number; unit_price: number }[]
  aftersale: { id: number; status: string } | null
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

export default function OrderDetailPage() {
  const orderNo = useRouter().params.order_no || ''
  const [order, setOrder] = useState<OrderDetail | null>(null)

  function load() {
    request<OrderDetail>(`/api/orders/${orderNo}`).then(setOrder).catch(() => setOrder(null))
  }
  useEffect(load, [orderNo])
  if (!order) return <View className='page'>加载中</View>

  return (
    <View className='page'>
      <View className='card'>
        <Text className='title'>{statusText[order.status] || order.status}</Text>
        <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>{order.address?.name} {order.address?.phone}</Text>
        <Text className='muted'>{order.address?.detail}</Text>
      </View>
      {order.items.map((item) => (
        <View className='card row' key={`${item.title}${item.spec}`}>
          <View>
            <Text className='title'>{item.title}</Text>
            <Text className='muted' style={{ display: 'block' }}>{item.spec} x{item.qty}</Text>
          </View>
          <Price cents={item.unit_price} />
        </View>
      ))}
      <View className='card row'><Text>实付</Text><Price cents={order.pay_amount} large /></View>
      {order.status === 'pending_pay' ? (
        <Button className='btn btn-block btn-danger' onClick={() => Taro.navigateTo({ url: `/packageTrade/pages/pay/index?order_no=${order.order_no}` })}>去支付</Button>
      ) : null}
      {order.status === 'paid' && !order.aftersale ? (
        <Button className='btn btn-block' style={{ marginTop: '16px' }} onClick={async () => {
          await request('/api/aftersales', { method: 'POST', data: { order_no: order.order_no, reason: '不想要了' } })
          load()
        }}>申请退款</Button>
      ) : null}
      {order.aftersale && order.aftersale.status !== 'refunded' ? (
        <Button className='btn btn-block btn-ghost' style={{ marginTop: '16px' }} onClick={async () => {
          await request(`/api/aftersales/${order.aftersale!.id}/mock-refund`, { method: 'POST' })
          load()
        }}>模拟退款到账</Button>
      ) : null}
      {order.status === 'fulfilling' ? (
        <Button className='btn btn-block' style={{ marginTop: '16px' }} onClick={async () => {
          await request(`/api/orders/${order.order_no}/confirm`, { method: 'POST' })
          load()
        }}>确认收货</Button>
      ) : null}
    </View>
  )
}
