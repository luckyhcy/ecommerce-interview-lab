import { Button, Input, Text, View } from '@tarojs/components'
import Taro from '@tarojs/taro'
import { useState } from 'react'
import { request } from '../../../services/request'

export default function LoginPage() {
  const [code, setCode] = useState('demo-user')

  async function login() {
    const data = await request<{ token: string }>('/api/auth/login', { method: 'POST', data: { code } })
    Taro.setStorageSync('token', data.token)
    Taro.showToast({ title: '已登录', icon: 'success' })
    Taro.navigateBack().catch(() => Taro.switchTab({ url: '/pages/profile/index' }))
  }

  return (
    <View className='page'>
      <View className='card'>
        <Text className='title'>开发环境登录码</Text>
        <Text className='muted' style={{ display: 'block', margin: '12px 0 20px' }}>生产环境把 wx.login 的 code 交给 jscode2session。这里同一个 code 对应同一个 openid。</Text>
        <Input className='input' value={code} onInput={(e) => setCode(e.detail.value)} />
        <Button className='btn btn-block' onClick={login}>登录</Button>
      </View>
    </View>
  )
}
