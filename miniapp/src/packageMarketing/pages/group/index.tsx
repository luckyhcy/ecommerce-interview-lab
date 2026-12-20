import { Button, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { Price } from '../../../components/Price'
import { ensureLogin, request } from '../../../services/request'

interface Activity {
  id: number
  title: string
  group_price: number
  group_size: number
  open_groups: number
}

interface OpenGroup {
  id: number
  current_size: number
}

export default function GroupPage() {
  const [rows, setRows] = useState<Activity[]>([])
  const [opened, setOpened] = useState<Record<number, OpenGroup[]>>({})

  async function load() {
    const activities = await request<Activity[]>('/api/group-activities')
    setRows(activities)
    const map: Record<number, OpenGroup[]> = {}
    for (const item of activities) {
      map[item.id] = await request<OpenGroup[]>(`/api/group-activities/${item.id}/orders`)
    }
    setOpened(map)
  }
  useDidShow(() => { load().catch(() => setRows([])) })

  async function addressId() {
    const addresses = await request<{ id: number }[]>('/api/addresses')
    if (!addresses.length) {
      Taro.showToast({ title: '请先添加地址', icon: 'none' })
      return 0
    }
    return addresses[0].id
  }

  async function open(id: number) {
    if (!ensureLogin()) return
    const address_id = await addressId()
    if (!address_id) return
    const data = await request<{ order: { order_no: string } }>(`/api/group-activities/${id}/open`, {
      method: 'POST',
      header: { 'Idempotency-Key': `open-${id}-${Date.now()}` },
      data: { address_id }
    })
    Taro.navigateTo({ url: `/packageTrade/pages/pay/index?order_no=${data.order.order_no}` })
  }

  async function join(groupId: number) {
    if (!ensureLogin()) return
    const address_id = await addressId()
    if (!address_id) return
    const data = await request<{ order: { order_no: string } }>(`/api/group-orders/${groupId}/join`, {
      method: 'POST',
      header: { 'Idempotency-Key': `join-${groupId}-${Date.now()}` },
      data: { address_id }
    })
    Taro.navigateTo({ url: `/packageTrade/pages/pay/index?order_no=${data.order.order_no}` })
  }

  return (
    <View className='page'>
      {rows.map((item) => (
        <View className='card' key={item.id}>
          <Text className='title'>{item.title}</Text>
          <Text className='muted' style={{ display: 'block', margin: '8px 0 16px' }}>{item.group_size} 人成团</Text>
          <View className='row'>
            <Price cents={item.group_price} large />
            <Button className='btn' onClick={() => open(item.id)}>开团</Button>
          </View>
          {(opened[item.id] || []).map((group) => (
            <View className='row' key={group.id} style={{ marginTop: '16px' }}>
              <Text className='muted'>团 {group.id} · 已支付 {group.current_size}/{item.group_size}</Text>
              <Button className='btn btn-ghost' onClick={() => join(group.id)}>去参团</Button>
            </View>
          ))}
        </View>
      ))}
    </View>
  )
}
