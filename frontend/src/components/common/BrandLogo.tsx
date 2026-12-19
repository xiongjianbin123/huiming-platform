import { assetUrl } from '../../config/platform'
import './BrandLogo.css'

/** Display the supplied artwork unchanged; crop its screenshot margins in CSS. */
export default function BrandLogo({ variant = 'mark', size = 'normal' }: { variant?: 'mark' | 'wordmark'; size?: 'normal' | 'large' }) {
  return <span className={`hm-official-logo hm-official-logo--${variant} hm-official-logo--${size}`} role="img" aria-label="汇铭智能">
    <img src={assetUrl(variant === 'wordmark' ? '/brand/huiming-horizontal.jpg' : '/brand/huiming-stacked.jpg')} alt="" aria-hidden="true" decoding="async" />
  </span>
}
