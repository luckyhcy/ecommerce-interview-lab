import { Text, View } from '@tarojs/components'
import { useMemo } from 'react'

export interface SkuItem {
  id: number
  sale_price: number
  market_price: number
  stock: number
  specs: Record<string, string>
}

export interface AttributeItem {
  name: string
  values: string[]
}

export function SkuSelector({
  attributes,
  skus,
  selected,
  onChange
}: {
  attributes: AttributeItem[]
  skus: SkuItem[]
  selected: Record<string, string>
  onChange: (next: Record<string, string>, sku: SkuItem | null) => void
}) {
  const matched = useMemo(() => {
    return (
      skus.find((sku) => attributes.every((attr) => !selected[attr.name] || sku.specs[attr.name] === selected[attr.name])) || null
    )
  }, [attributes, selected, skus])

  function pick(name: string, value: string) {
    const next = { ...selected, [name]: value }
    const sku =
      skus.find((item) => attributes.every((attr) => next[attr.name] && item.specs[attr.name] === next[attr.name])) || null
    onChange(next, sku)
  }

  return (
    <View>
      {attributes.map((attr) => (
        <View key={attr.name}>
          <Text className='muted'>{attr.name}</Text>
          <View className='chip-row'>
            {attr.values.map((value) => (
              <Text key={value} className={selected[attr.name] === value ? 'chip on' : 'chip'} onClick={() => pick(attr.name, value)}>
                {value}
              </Text>
            ))}
          </View>
        </View>
      ))}
      <Text className='muted'>{matched ? `库存 ${matched.stock}` : '请选择完整规格'}</Text>
    </View>
  )
}
