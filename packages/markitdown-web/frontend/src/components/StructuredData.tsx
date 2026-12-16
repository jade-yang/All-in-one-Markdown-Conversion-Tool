import { Helmet } from 'react-helmet-async';

interface StructuredDataProps {
  type?: 'WebApplication' | 'WebSite';
  name?: string;
  description?: string;
  url?: string;
}

const SITE_URL = 'https://markdown.906100.xyz';

export function StructuredData({
  type = 'WebApplication',
  name = 'MarkItDown Playground',
  description = 'Convert any file to Markdown. PDF, DOCX, XLSX, PPTX, EPUB, images, audio & 20+ formats.',
  url = SITE_URL,
}: StructuredDataProps) {
  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': type,
    name,
    description,
    url,
    logo: `${SITE_URL}/logo.webp`,
    image: `${SITE_URL}/og-image.png`,
    applicationCategory: 'UtilityApplication',
    operatingSystem: 'Web',
    offers: {
      '@type': 'Offer',
      price: '0',
      priceCurrency: 'USD',
    },
    author: {
      '@type': 'Organization',
      name: 'Microsoft AutoGen',
      url: 'https://github.com/microsoft/markitdown',
    },
    browserRequirements: 'Requires JavaScript. Supports all modern browsers.',
  };

  return (
    <Helmet>
      <script type="application/ld+json">
        {JSON.stringify(jsonLd)}
      </script>
    </Helmet>
  );
}
