import { Button, Input, Text, View } from '@tarojs/components'
import Taro, { useDidShow } from '@tarojs/taro'
import { useState } from 'react'
import { getToken, request } from '../../services/request'

interface Me {
  nickname: string
  phone: string
  invite_code: string
}

export default function ProfilePage() {
  const [me, setMe] = useState<Me | null>(null)
  const [phone, setPhone] = useState('')
  const [invite, setInvite] = useState('')

  useDidShow(() => {
    if (!getToken()) {
      setMe(null)
      return
    }
    request<Me>('/api/me').then(setMe).catch(() => setMe(null))
  })

  async function bindPhone() {
    await request('/api/auth/phone', { method: 'POST', data: { phone_code: phone } })
    Taro.showToast({ title: '已绑定', icon: 'success' })
    const next = await request<Me>('/api/me')
    setMe(next)
  }

  async function subscribe() {
    try {
      await Taro.requestSubscribeMessage({ tmplIds: ['interview-order-paid'], entityIds: [] })
    } catch {
      // H5 或未配置模板时仍记录一次授权，方便面试演示链路。
    }
    await request('/api/me/subscriptions', { method: 'POST', data: { template_id: 'interview-order-paid', status: 'accept' } })
    Taro.showToast({ title: '已记录订阅', icon: 'none' })
  }

  if (!me) {
    return (
      <View className='page'>
        <View className='card'>
          <Text className='title'>登录后查看订单和地址</Text>
          <Button className='btn btn-block' style={{ marginTop: '24px' }} onClick={() => Taro.navigateTo({ url: '/packageUser/pages/login/index' })}>微信登录（开发码）</Button>
        </View>
      </View>
    )
  }

  return (
    <View className='page'>
      <View className='card'>
        <Text className='title'>{me.nickname}</Text>
        <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>邀请码 {me.invite_code}</Text>
        <Text className='muted' style={{ display: 'block', marginTop: '8px' }}>手机 {me.phone || '未绑定'}</Text>
      </View>
      <View className='card'>
        <Input className='input' placeholder='11 位手机号' value={phone} onInput={(e) => setPhone(e.detail.value)} />
        <Button className='btn' onClick={bindPhone}>获取手机号（开发直传）</Button>
        <Button className='btn btn-ghost' style={{ marginTop: '16px' }} openType='getPhoneNumber'>微信获取手机号</Button>
      </View>
      <View className='card' onClick={() => Taro.navigateTo({ url: '/packageUser/pages/address/index' })}>
        <Text className='title'>收货地址</Text>
      </View>
      <View className='card' onClick={() => Taro.navigateTo({ url: '/packageUser/pages/coupons/index' })}>
        <Text className='title'>优惠券</Text>
      </View>
      <View className='card' onClick={() => Taro.navigateTo({ url: '/packageTrade/pages/orders/index' })}>
        <Text className='title'>我的订单</Text>
      </View>
      <View className='card'>
        <Button className='btn btn-ghost' onClick={subscribe}>订阅发货消息</Button>
        <Button className='btn btn-ghost' style={{ marginTop: '16px' }} openType='contact'>联系客服</Button>
      </View>
      <View className='card'>
        <Input className='input' placeholder='填写邀请码' value={invite} onInput={(e) => setInvite(e.detail.value)} />
        <Button className='btn' onClick={() => request('/api/distribution/bind', { method: 'POST', data: { invite_code: invite } }).then(() => Taro.showToast({ title: '已绑定', icon: 'success' }))}>绑定分销邀请人</Button>
      </View>
    </View>
  )
}
