import { Button, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { Price } from '../../../components/Price'
import { ensureLogin, request } from '../../../services/request'

interface Activity {
  id: number
  title: string
  seckill_price: number
  stock: number
}

export default function SeckillPage() {
  const [rows, setRows] = useState<Activity[]>([])
  useDidShow(() => {
    request<Activity[]>('/api/seckill/activities').then(setRows).catch(() => setRows([]))
  })

  async function rush(id: number) {
    if (!ensureLogin()) return
    const addresses = await request<{ id: number }[]>('/api/addresses')
    if (!addresses.length) {
      Taro.showToast({ title: '请先添加地址', icon: 'none' })
      Taro.navigateTo({ url: '/packageUser/pages/address/index' })
      return
    }
    const ticket = await request<{ id: number; status: string; order_no?: string }>(`/api/seckill/${id}/rush`, {
      method: 'POST',
      data: { address_id: addresses[0].id }
    })
    for (let i = 0; i < 20; i += 1) {
      const current = await request<{ status: string; order_no?: string }>(`/api/seckill/tickets/${ticket.id}`)
      if (current.status === 'success' && current.order_no) {
        Taro.navigateTo({ url: `/packageTrade/pages/pay/index?order_no=${current.order_no}` })
        return
      }
      if (current.status === 'failed') {
        Taro.showToast({ title: '秒杀失败', icon: 'none' })
        return
      }
      await new Promise((resolve) => setTimeout(resolve, 500))
    }
    Taro.showToast({ title: '排队处理中', icon: 'none' })
  }

  return (
    <View className='page'>
      {rows.map((item) => (
        <View className='card' key={item.id}>
          <Text className='tag'>秒杀</Text>
          <Text className='title'>{item.title}</Text>
          <View className='row' style={{ marginTop: '16px' }}>
            <Price cents={item.seckill_price} large />
            <Button className='btn btn-danger' onClick={() => rush(item.id)}>马上抢</Button>
          </View>
        </View>
      ))}
      {rows.length === 0 ? <View className='empty'>没有进行中的秒杀</View> : null}
    </View>
  )
}
