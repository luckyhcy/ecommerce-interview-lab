import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { View } from '@tarojs/components'
import { CouponCard } from '../../../components/CouponCard'
import { request } from '../../../services/request'

interface Template {
  id: number
  name: string
  threshold: number
  discount: number
}

interface Mine {
  id: number
  name: string
  threshold: number
  discount: number
  status: string
}

export default function CouponsPage() {
  const [templates, setTemplates] = useState<Template[]>([])
  const [mine, setMine] = useState<Mine[]>([])

  function load() {
    request<{ templates: Template[]; mine: Mine[] }>('/api/coupons').then((data) => {
      setTemplates(data.templates)
      setMine(data.mine)
    }).catch(() => undefined)
  }
  useDidShow(load)

  return (
    <View className='page'>
      {templates.map((item) => (
        <CouponCard key={item.id} name={item.name} threshold={item.threshold} discount={item.discount} action='领取' onClick={async () => {
          await request(`/api/coupons/${item.id}/claim`, { method: 'POST' })
          Taro.showToast({ title: '已领取', icon: 'success' })
          load()
        }} />
      ))}
      {mine.map((item) => (
        <CouponCard key={`m${item.id}`} name={`${item.name}（${item.status}）`} threshold={item.threshold} discount={item.discount} />
      ))}
    </View>
  )
}
