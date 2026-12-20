import { Button, Input, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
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

const empty = { name: '', phone: '', province: '', city: '', district: '', detail: '', is_default: 1 }

export default function AddressPage() {
  const [rows, setRows] = useState<Address[]>([])
  const [form, setForm] = useState(empty)

  function load() {
    request<Address[]>('/api/addresses').then(setRows).catch(() => setRows([]))
  }
  useDidShow(load)

  function setField(key: keyof typeof empty, value: string) {
    setForm((prev) => ({ ...prev, [key]: value }))
  }

  async function chooseWechat() {
    try {
      const picked = await Taro.chooseAddress()
      setForm({
        name: picked.userName,
        phone: picked.telNumber,
        province: picked.provinceName,
        city: picked.cityName,
        district: picked.countyName,
        detail: picked.detailInfo,
        is_default: 1
      })
    } catch {
      Taro.showToast({ title: '当前环境请手动填写', icon: 'none' })
    }
  }

  async function save() {
    await request('/api/addresses', { method: 'POST', data: form })
    setForm(empty)
    load()
  }

  return (
    <View className='page'>
      {rows.map((item) => (
        <View className='card' key={item.id}>
          <Text className='title'>{item.name} {item.phone} {item.is_default ? '默认' : ''}</Text>
          <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>{item.province}{item.city}{item.district}{item.detail}</Text>
        </View>
      ))}
      <View className='card'>
        <Input className='input' placeholder='收货人' value={form.name} onInput={(e) => setField('name', e.detail.value)} />
        <Input className='input' placeholder='手机' value={form.phone} onInput={(e) => setField('phone', e.detail.value)} />
        <Input className='input' placeholder='省' value={form.province} onInput={(e) => setField('province', e.detail.value)} />
        <Input className='input' placeholder='市' value={form.city} onInput={(e) => setField('city', e.detail.value)} />
        <Input className='input' placeholder='区' value={form.district} onInput={(e) => setField('district', e.detail.value)} />
        <Input className='input' placeholder='详细地址' value={form.detail} onInput={(e) => setField('detail', e.detail.value)} />
        <Button className='btn btn-ghost btn-block' onClick={chooseWechat}>从微信选择地址</Button>
        <Button className='btn btn-block' style={{ marginTop: '16px' }} onClick={save}>保存地址</Button>
      </View>
    </View>
  )
}
