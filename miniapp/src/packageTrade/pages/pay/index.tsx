import { Button, Text, View } from '@tarojs/components'
import Taro, { useRouter } from '@tarojs/taro'
import { useEffect, useState } from 'react'
import { Price } from '../../../components/Price'
import { request } from '../../../services/request'

export default function PayPage() {
  const router = useRouter()
  const orderNo = router.params.order_no || ''
  const [paymentNo, setPaymentNo] = useState('')
  const [amount, setAmount] = useState(0)
  const [ready, setReady] = useState(false)

  useEffect(() => {
    if (!orderNo) return
    request<{ pay_amount: number }>(`/api/orders/${orderNo}`).then((order) => setAmount(order.pay_amount)).catch(() => undefined)
  }, [orderNo])

  async function prepare() {
    const data = await request<{ payment_no: string; amount: number }>('/api/payments/prepay', { method: 'POST', data: { order_no: orderNo } })
    setPaymentNo(data.payment_no)
    setAmount(data.amount)
    setReady(true)
    return data.payment_no
  }

  async function pay(mode: 'notify' | 'drop') {
    const current = paymentNo || await prepare()
    const result = await request<{ result: string }>('/api/payments/mock/confirm', { method: 'POST', data: { payment_no: current, mode } })
    if (mode === 'drop') {
      Taro.showToast({ title: '已支付，回调丢失', icon: 'none' })
      return
    }
    Taro.showToast({ title: result.result === 'success' ? '支付成功' : result.result, icon: 'none' })
    Taro.redirectTo({ url: `/packageTrade/pages/order-detail/index?order_no=${orderNo}` })
  }

  async function sync() {
    const current = paymentNo || await prepare()
    const result = await request<{ result: string }>(`/api/payments/${current}/sync`, { method: 'POST' })
    Taro.showToast({ title: result.result, icon: 'none' })
    if (result.result === 'success' || result.result === 'duplicate') {
      Taro.redirectTo({ url: `/packageTrade/pages/order-detail/index?order_no=${orderNo}` })
    }
  }

  return (
    <View className='page'>
      <View className='card'>
        <Text className='muted'>订单 {orderNo}</Text>
        <View style={{ marginTop: '12px' }}><Price cents={amount} large /></View>
        <Text className='muted' style={{ display: 'block', marginTop: '12px' }}>这里代替 wx.requestPayment。验签和状态更新仍在服务端完成。</Text>
      </View>
      {!ready ? <Button className='btn btn-block' onClick={prepare}>生成预支付单</Button> : null}
      <Button className='btn btn-block btn-danger' style={{ marginTop: '16px' }} onClick={() => pay('notify')}>模拟支付成功</Button>
      <Button className='btn btn-block btn-ghost' style={{ marginTop: '16px' }} onClick={() => pay('drop')}>支付成功但通知丢失</Button>
      <Button className='btn btn-block btn-ghost' style={{ marginTop: '16px' }} onClick={sync}>补偿查单</Button>
    </View>
  )
}
